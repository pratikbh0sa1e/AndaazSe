"""End-to-end pipeline orchestration for Andaaz Se."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import perf_counter
from typing import TypeVar

from andaaz.config import Settings, load_settings, validate_startup
from andaaz.errors import ConfigError, InputError, ProviderError
from andaaz.logging_conf import get_logger, log_stage, stage_checkpoint, stage_listener_context
from andaaz.providers.agent_local import LocalAgentProvider, corroborate_ingredients
from andaaz.providers.base import (
    AgentProvider,
    StorageProvider,
    STTProvider,
    VisionProvider,
    VisionResult,
)
from andaaz.providers.factory import (
    get_agent_provider,
    get_storage_provider,
    get_stt_provider,
    get_vision_provider,
)
from andaaz.providers.storage_local import LocalStorageProvider
from andaaz.providers.stt_local import LocalWhisperSTTProvider
from andaaz.providers.vision_local import LocalVisionProvider, select_frames
from andaaz.render import write_recipe_html
from andaaz.review import review_recipe
from andaaz.schemas import Recipe, Segment
from andaaz.utils.audio import extract_audio
from andaaz.utils.correlation import get_job_id, job_context, submit_with_context
from andaaz.utils.frames import extract_frames

logger = get_logger("pipeline")

T = TypeVar("T")


@dataclass
class _ResolvedProviders:
    storage: StorageProvider
    stt: STTProvider
    vision: VisionProvider
    agent: AgentProvider
    labels: dict[str, str]


def _with_fallback(
    allow_fallback: bool,
    stage: str,
    primary_fn: Callable[[], T],
    fallback_fn: Callable[[], T],
    providers: dict[str, str],
    provider_key: str,
) -> T:
    try:
        return primary_fn()
    except ProviderError as exc:
        if not allow_fallback:
            raise
        logger.warning(
            "provider_fallback_triggered",
            extra={
                "stage": stage,
                "provider": providers.get(provider_key),
                "extra_data": {"error": str(exc)},
            },
        )
        providers[provider_key] = "local"
        providers["fallback_used"] = "true"
        return fallback_fn()


def _resolve_providers(
    cfg: Settings,
    storage: StorageProvider | None,
    stt: STTProvider | None,
    vision: VisionProvider | None,
    agent: AgentProvider | None,
) -> _ResolvedProviders:
    labels: dict[str, str] = {
        "stt": stt.name if stt else cfg.stt_provider,
        "vision": vision.name if vision else cfg.vision_provider,
        "llm": cfg.llm_provider,
        "storage": storage.name if storage else cfg.storage_provider,
        "agent": agent.name if agent else cfg.agent_provider,
    }
    if storage is None or stt is None or vision is None or agent is None:
        try:
            validate_startup(cfg)
        except ConfigError:
            if not cfg.allow_fallback:
                raise
            logger.warning("startup_aws_failed_falling_back_to_local")
            labels.update(
                {
                    "stt": "local",
                    "vision": "local",
                    "llm": "local",
                    "storage": "local",
                    "agent": "local",
                    "fallback_used": "true",
                }
            )
            storage = storage or LocalStorageProvider(cfg.data_dir)
            stt = stt or LocalWhisperSTTProvider(cfg)
            vision = vision or LocalVisionProvider(cfg)
            agent = agent or LocalAgentProvider()

    return _ResolvedProviders(
        storage=storage or get_storage_provider(cfg),
        stt=stt or get_stt_provider(cfg, storage=storage or get_storage_provider(cfg)),
        vision=vision or get_vision_provider(cfg),
        agent=agent or get_agent_provider(cfg),
        labels=labels,
    )


def sample_frames(
    video_path: Path,
    out_dir: Path,
    cfg: Settings,
    resolved: _ResolvedProviders,
    job_id: str,
) -> list[tuple[float, Path]]:
    """Sample frames from the video and upload each JPEG to the configured storage."""
    frames = extract_frames(
        video_path,
        out_dir,
        interval_s=cfg.frame_interval_s,
        max_frames=cfg.max_frames,
    )
    for idx, (_, frame_path) in enumerate(frames, start=1):
        key = f"jobs/{job_id}/frames/{idx:04d}.jpg"

        def upload_primary(fp: Path = frame_path, k: str = key) -> str:
            return resolved.storage.upload_file(fp, key=k)

        def upload_fallback(fp: Path = frame_path, k: str = key) -> str:
            return LocalStorageProvider(cfg.data_dir).upload_file(fp, key=k)

        _with_fallback(
            cfg.allow_fallback,
            "frames",
            upload_primary,
            upload_fallback,
            resolved.labels,
            "storage",
        )
    return frames


def transcribe(
    audio_path: Path,
    cfg: Settings,
    resolved: _ResolvedProviders,
    job_id: str,
) -> list[Segment]:
    """Transcribe extracted audio with optional fallback to local Whisper."""
    return _with_fallback(
        cfg.allow_fallback,
        "stt",
        lambda: resolved.stt.transcribe(audio_path, job_id=job_id),
        lambda: LocalWhisperSTTProvider(cfg).transcribe(audio_path, job_id=job_id),
        resolved.labels,
        "stt",
    )


def describe_frames(
    frames: list[tuple[float, Path]],
    cfg: Settings,
    resolved: _ResolvedProviders,
    job_id: str,
    speech: list[Segment] | None = None,
) -> VisionResult:
    """Report the actual local analysis mode, including failed Ollama attempts."""
    if isinstance(resolved.vision, LocalVisionProvider) and resolved.vision.model:
        frames = select_frames(frames, cfg.local_vision_frame_budget, speech or [])
    result = _with_fallback(
        cfg.allow_fallback,
        "vision",
        lambda: resolved.vision.analyze_frames(frames, job_id=job_id),
        lambda: LocalVisionProvider().analyze_frames(frames, job_id=job_id),
        resolved.labels,
        "vision",
    )
    if resolved.labels["vision"] == "local":
        if any(e.confidence for e in result.events):
            resolved.labels["vision"] = f"local (ollama: {cfg.local_vision_model})"
        else:
            resolved.labels["vision"] = "local (stub)"
            if result.n_failed_frames:
                resolved.labels["fallback_used"] = "true"
    return result


def _analyze(
    audio: Path,
    frames: list[tuple[float, Path]],
    cfg: Settings,
    resolved: _ResolvedProviders,
    job_id: str,
) -> tuple[list[Segment], VisionResult]:
    def speech() -> list[Segment]:
        segments = transcribe(audio, cfg, resolved, job_id)
        if not any(s.text.strip() for s in segments):
            raise InputError("No speech recognized. Check the audio and Whisper language.")
        return segments

    if not (
        cfg.local_parallel_inference
        and frames
        and isinstance(resolved.stt, LocalWhisperSTTProvider)
        and resolved.stt.settings.whisper_device == "cpu"
        and isinstance(resolved.vision, LocalVisionProvider)
        and resolved.vision.model
    ):
        segments = speech()
        return segments, describe_frames(frames, cfg, resolved, job_id, segments)

    # Keep progress monotonic. Speech owns the stage listener until it finishes.
    speech_done = Event()
    stop = Event()

    def vision() -> VisionResult:
        def checkpoint(stage: str) -> None:
            if stop.is_set():
                raise CancelledError
            if speech_done.is_set() and listener:
                listener(stage)

        with stage_listener_context(checkpoint) as listener:
            return describe_frames(frames, cfg, resolved, job_id)

    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="local-vision") as pool:
        pending = submit_with_context(pool, vision)
        try:
            segments = speech()
            stage_checkpoint("vision")
            speech_done.set()
            return segments, pending.result()
        finally:
            # Stop at the next frame if speech fails or the user cancels the job.
            stop.set()


def build_recipe(
    segments: list[Segment],
    vision_result: VisionResult,
    cfg: Settings,
    resolved: _ResolvedProviders,
    job_id: str,
) -> Recipe:
    """Synthesize a validated Recipe from transcript segments and visual events."""
    events = [e for e in vision_result.events if e.confidence > 0]
    recipe = _with_fallback(
        cfg.allow_fallback,
        "agent",
        lambda: resolved.agent.synthesize_recipe(
            segments=segments,
            events=events,
            job_id=job_id,
            providers=resolved.labels,
        ),
        lambda: LocalAgentProvider().synthesize_recipe(
            segments=segments,
            events=events,
            job_id=job_id,
            providers=resolved.labels,
        ),
        resolved.labels,
        "agent",
    )
    corroborate_ingredients(recipe, events)
    return review_recipe(recipe, segments, events, cfg.culinary_priors_enabled)


def write_outputs(
    recipe: Recipe,
    out_dir: Path,
    cfg: Settings,
    resolved: _ResolvedProviders,
    job_id: str,
) -> None:
    """Persist recipe.json and recipe.html locally and upload recipe.json to storage."""
    with log_stage(logger, "recipe", provider=resolved.labels["storage"]) as output_meta:
        recipe_json = recipe.model_dump_json(indent=2)
        json_path = out_dir / "recipe.json"
        json_path.write_text(recipe_json, encoding="utf-8")
        html_path = write_recipe_html(recipe, out_dir / "recipe.html")
        _with_fallback(
            cfg.allow_fallback,
            "recipe",
            lambda: resolved.storage.upload_bytes(
                recipe_json.encode("utf-8"),
                key=f"jobs/{job_id}/recipe.json",
                content_type="application/json",
            ),
            lambda: LocalStorageProvider(cfg.data_dir).upload_bytes(
                recipe_json.encode("utf-8"),
                key=f"jobs/{job_id}/recipe.json",
                content_type="application/json",
            ),
            resolved.labels,
            "storage",
        )
        output_meta["json_path"] = str(json_path)
        output_meta["html_path"] = str(html_path)


def process(
    video_path: Path,
    out_dir: Path | None = None,
    settings: Settings | None = None,
    storage: StorageProvider | None = None,
    stt: STTProvider | None = None,
    vision: VisionProvider | None = None,
    agent: AgentProvider | None = None,
) -> Recipe:
    """Process a cooking video into recipe.json and recipe.html, returning the validated Recipe."""
    resolved_settings = settings or load_settings()
    active_job = get_job_id()
    if active_job is None:
        with job_context():
            return process(
                video_path=video_path,
                out_dir=out_dir,
                settings=resolved_settings,
                storage=storage,
                stt=stt,
                vision=vision,
                agent=agent,
            )

    job_out_dir = out_dir or (resolved_settings.out_dir / active_job)
    job_out_dir.mkdir(parents=True, exist_ok=True)
    resolved = _resolve_providers(resolved_settings, storage, stt, vision, agent)

    with log_stage(
        logger,
        "pipeline",
        provider=f"{resolved.labels['stt']}+{resolved.labels['vision']}+{resolved.labels['agent']}",
    ) as meta:
        audio_path = extract_audio(video_path, job_out_dir)
        frames = sample_frames(video_path, job_out_dir, resolved_settings, resolved, active_job)
        segments, vision_result = _analyze(
            audio_path, frames, resolved_settings, resolved, active_job
        )
        transcript_lines = [f"[{s.start:6.2f}s - {s.end:6.2f}s] {s.text}" for s in segments]
        (job_out_dir / "transcript.txt").write_text(
            "\n".join(transcript_lines) + ("\n" if transcript_lines else ""),
            encoding="utf-8",
        )
        agent_start = perf_counter()
        recipe = build_recipe(segments, vision_result, resolved_settings, resolved, active_job)
        meta["synthesis_ms"] = round((perf_counter() - agent_start) * 1000, 2)
        write_outputs(recipe, job_out_dir, resolved_settings, resolved, active_job)

        meta["segments"] = len(segments)
        meta["frames"] = len(frames)
        meta["events"] = len(vision_result.events)
        meta["steps"] = len(recipe.steps)
        meta["uncertainties"] = recipe.uncertainty_count

    return recipe
