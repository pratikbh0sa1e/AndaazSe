"""FastAPI application for Andaaz Se."""

from __future__ import annotations

import re
import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from threading import Semaphore
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, File, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from andaaz.api.jobs import JobCancelled, JobRecord, JobStore
from andaaz.api.limits import SlidingWindowLimiter, extract_client_ip
from andaaz.config import REPO_ROOT, Settings, load_settings
from andaaz.errors import ConfigError, InputError, NotFoundError, ProviderError, RateLimitError
from andaaz.logging_conf import configure_logging, get_logger, stage_listener_context
from andaaz.pipeline import process
from andaaz.render import render_recipe_html
from andaaz.schemas import Recipe
from andaaz.utils.audio import get_video_duration_seconds
from andaaz.utils.correlation import get_job_id, job_context, new_job_id

logger = get_logger("api.main")

ALLOWED_EXTENSIONS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".wav"})
UPLOAD_CHUNK_BYTES = 1_048_576  # 1 MB chunks to bound memory during upload validation
_JOB_ID_PATH_PATTERN = re.compile(r"^/api/(?:jobs|recipes)/([a-zA-Z0-9_-]+)")

ProcessCallable = Callable[[Path, Path, Settings], Recipe]


class ProcessResponse(BaseModel):
    """Immediate response returned by POST /api/process."""

    job_id: str


class HealthResponse(BaseModel):
    """Health and active provider configuration response."""

    status: str
    providers: dict[str, str]


def _default_process(video_path: Path, out_dir: Path, settings: Settings) -> Recipe:
    return process(video_path=video_path, out_dir=out_dir, settings=settings)


def _error_response(
    status_code: int,
    exc: Exception,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    job_id = get_job_id()
    headers = {"X-Job-Id": job_id} if job_id else {}
    if extra_headers:
        headers.update(extra_headers)
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "type": type(exc).__name__,
                "message": str(exc),
                "job_id": job_id,
            }
        },
        headers=headers,
    )


async def _save_validated_upload(
    file: UploadFile,
    job_id: str,
    settings: Settings,
) -> Path:
    """Validate extension and max upload size, writing to a generated server filename."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise InputError(f"Unsupported file type '{suffix or 'none'}'. Allowed: {allowed}")

    uploads_dir = settings.data_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    # Never trust client filenames on disk; bind upload path strictly to generated job_id.
    target = uploads_dir / f"{job_id}{suffix}"
    max_bytes = settings.max_upload_mb * 1024 * 1024
    total_bytes = 0

    try:
        with target.open("wb") as handle:
            while True:
                chunk = await file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise InputError(
                        f"Upload exceeds maximum allowed size of {settings.max_upload_mb} MB."
                    )
                handle.write(chunk)
        if total_bytes == 0:
            raise InputError("Uploaded file is empty.")
    except Exception:
        if target.exists():
            target.unlink()
        raise
    finally:
        await file.close()

    if settings.max_video_seconds > 0:
        duration = get_video_duration_seconds(target)
        if duration is not None and duration > settings.max_video_seconds:
            target.unlink(missing_ok=True)
            raise InputError(
                f"Video duration ({duration:.0f}s) exceeds maximum allowed "
                f"{settings.max_video_seconds}s."
            )

    return target


def _run_job_in_background(
    job_id: str,
    video_path: Path,
    settings: Settings,
    store: JobStore,
    process_fn: ProcessCallable,
    job_semaphore: Semaphore | None = None,
) -> None:
    """Execute pipeline under job_context and update JobStore on stages, success, or failure."""
    out_dir = settings.out_dir / job_id
    with (
        job_context(job_id),
        stage_listener_context(lambda stage: store.set_stage(job_id, stage)),
    ):
        acquired = False
        try:
            if job_semaphore is not None:
                job_semaphore.acquire()
                acquired = True
            store.set_running(job_id)
            recipe = process_fn(video_path, out_dir, settings)
            store.set_done(job_id, recipe)
        except JobCancelled:
            return
        except Exception as exc:
            logger.error(
                "api_job_failed",
                extra={"extra_data": {"error": str(exc), "error_type": type(exc).__name__}},
            )
            store.set_failed(job_id, str(exc))
        finally:
            if acquired and job_semaphore is not None:
                job_semaphore.release()


def _register_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def attach_job_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        match = _JOB_ID_PATH_PATTERN.match(request.url.path)
        correlation_job_id = match.group(1) if match else new_job_id()
        with job_context(correlation_job_id):
            response = await call_next(request)
            response.headers["X-Job-Id"] = get_job_id() or correlation_job_id
            return response


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(InputError)
    async def handle_input_error(_: Request, exc: InputError) -> JSONResponse:
        return _error_response(400, exc)

    @app.exception_handler(NotFoundError)
    async def handle_not_found_error(_: Request, exc: NotFoundError) -> JSONResponse:
        return _error_response(404, exc)

    @app.exception_handler(ProviderError)
    async def handle_provider_error(_: Request, exc: ProviderError) -> JSONResponse:
        return _error_response(502, exc)

    @app.exception_handler(ConfigError)
    async def handle_config_error(_: Request, exc: ConfigError) -> JSONResponse:
        return _error_response(500, exc)

    @app.exception_handler(RateLimitError)
    async def handle_rate_limit_error(_: Request, exc: RateLimitError) -> JSONResponse:
        return _error_response(429, exc, extra_headers={"Retry-After": str(exc.retry_after_s)})


def _register_process_routes(
    app: FastAPI,
    cfg: Settings,
    store: JobStore,
    pipeline_runner: ProcessCallable,
    upload_limiter: SlidingWindowLimiter | None = None,
    job_semaphore: Semaphore | None = None,
) -> None:
    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            providers={
                "stt": cfg.stt_provider,
                "vision": "local (stub)"
                if cfg.vision_provider == "local" and cfg.local_vision_mode == "stub"
                else cfg.vision_provider,
                "llm": cfg.llm_provider,
                "storage": cfg.storage_provider,
                "agent": cfg.agent_provider,
            },
        )

    @app.post("/api/process", response_model=ProcessResponse)
    async def start_process(
        request: Request,
        response: Response,
        background_tasks: BackgroundTasks,
        language: Literal["English", "Hindi", "Hinglish"] | None = None,
        file: UploadFile = File(...),  # noqa: B008
    ) -> ProcessResponse:
        if upload_limiter is not None:
            upload_limiter.check(extract_client_ip(request))
        job_id = get_job_id() or new_job_id()
        video_path = await _save_validated_upload(file, job_id=job_id, settings=cfg)
        if language and cfg.agent_provider == "local" and cfg.llm_provider == "local":
            settings = cfg.model_copy(
                update={"recipe_language": language, "local_agent_mode": "ollama"}
            )
        else:
            settings = cfg
        token = secrets.token_urlsafe(32)
        store.create(job_id, media_token=token)
        response.set_cookie(
            "andaaz_media",
            token,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
            max_age=30 * 86400,
            path=f"/api/jobs/{job_id}/source",
        )
        background_tasks.add_task(
            _run_job_in_background,
            job_id,
            video_path,
            settings,
            store,
            pipeline_runner,
            job_semaphore,
        )
        return ProcessResponse(job_id=job_id)


def _register_job_routes(app: FastAPI, store: JobStore) -> None:
    @app.get("/api/jobs/{job_id}", response_model=JobRecord)
    def get_job(job_id: str) -> JobRecord:
        rec = store.get(job_id)
        if rec is None:
            raise NotFoundError(f"Job '{job_id}' was not found.")
        return rec

    @app.post("/api/jobs/{job_id}/cancel", response_model=JobRecord)
    def cancel_job(job_id: str) -> JobRecord:
        store.cancel(job_id)
        return get_job(job_id)


def _register_source(app: FastAPI, cfg: Settings, store: JobStore) -> None:
    @app.get("/api/jobs/{job_id}/source")
    def get_source(job_id: str, request: Request) -> FileResponse:
        token = request.cookies.get("andaaz_media", "")
        if not re.fullmatch("[0-9a-f]{12}", job_id) or not store.can_stream(job_id, token):
            raise NotFoundError("No source for this job.")
        for suffix in ALLOWED_EXTENSIONS:
            path = cfg.data_dir / "uploads" / (job_id + suffix)
            if path.is_file() and not path.is_symlink():
                return FileResponse(
                    path,
                    headers={
                        "Cache-Control": "private, no-store",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
        raise NotFoundError("Source file unavailable.")


def _register_recipe_routes(app: FastAPI, cfg: Settings, store: JobStore) -> None:
    @app.get("/api/recipes/{job_id}", response_model=Recipe)
    def get_recipe_json(job_id: str) -> Recipe:
        rec = store.get(job_id)
        if rec is not None and rec.recipe is not None:
            return rec.recipe
        json_path = cfg.out_dir / job_id / "recipe.json"
        if rec is None and json_path.exists():
            return Recipe.model_validate_json(json_path.read_text(encoding="utf-8"))
        if rec is None:
            raise NotFoundError(f"Recipe for job '{job_id}' was not found.")
        raise InputError(f"Recipe for job '{job_id}' is not ready (status={rec.status}).")

    @app.get("/api/recipes/{job_id}/html", response_class=HTMLResponse)
    def get_recipe_html(job_id: str) -> HTMLResponse:
        html_path = cfg.out_dir / job_id / "recipe.html"
        rec = store.get(job_id)
        if rec is None and html_path.exists():
            return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
        if rec is not None and rec.recipe is not None:
            return HTMLResponse(content=render_recipe_html(rec.recipe))
        raise NotFoundError(f"HTML recipe for job '{job_id}' was not found.")


def create_app(
    settings: Settings | None = None,
    process_fn: ProcessCallable | None = None,
    dist_dir: Path | None = None,
) -> FastAPI:
    """Build and configure the FastAPI application."""
    cfg = settings or load_settings()
    configure_logging(cfg)
    store = JobStore(cfg.data_dir / "jobs.sqlite3")
    pipeline_runner = process_fn or _default_process

    app = FastAPI(title="Andaaz Se API", version="0.1.0")
    app.state.job_store = store
    app.state.settings = cfg

    upload_limiter = (
        SlidingWindowLimiter(cfg.upload_rate_limit_per_min) if cfg.rate_limit_enabled else None
    )
    job_semaphore = Semaphore(cfg.max_concurrent_jobs)
    _register_middleware(app)
    _register_error_handlers(app)
    _register_process_routes(app, cfg, store, pipeline_runner, upload_limiter, job_semaphore)
    _register_job_routes(app, store)
    _register_source(app, cfg, store)
    _register_recipe_routes(app, cfg, store)

    frontend_dist = dist_dir or (REPO_ROOT / "frontend" / "dist")
    if frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    return app


app = create_app()
