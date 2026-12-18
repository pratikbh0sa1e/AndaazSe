"""End-to-end pipeline orchestration for Andaaz Se."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from andaaz.config import Settings, load_settings, validate_startup
from andaaz.errors import ConfigError, ProviderError
from andaaz.logging_conf import get_logger, log_stage
from andaaz.providers.agent_local import LocalAgentProvider
from andaaz.providers.base import AgentProvider, StorageProvider, STTProvider, VisionProvider
from andaaz.providers.factory import (
    get_agent_provider,
    get_storage_provider,
    get_stt_provider,
    get_vision_provider,
)
from andaaz.providers.storage_local import LocalStorageProvider
from andaaz.providers.stt_local import LocalWhisperSTTProvider
from andaaz.providers.vision_local import LocalVisionProvider
from andaaz.render import write_recipe_html
from andaaz.schemas import Recipe
from andaaz.utils.audio import extract_audio
from andaaz.utils.correlation import get_job_id, job_context
from andaaz.utils.frames import extract_frames

logger = get_logger("pipeline")

T = TypeVar("T")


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
    cfg = settings or load_settings()

    active_job = get_job_id()
    if active_job is None:
        with job_context() as new_id:
            return (
                process(
                    video_path=video_path,
                    out_dir=out_dir,
                    settings=cfg,
                    storage=storage,
                    stt=stt,
                    vision=vision,
                    agent=agent,
                )
                if new_id
                else Recipe(name="")
            )  # pragma: no cover

    job_id = active_job
    target_dir = out_dir or (cfg.out_dir / job_id)
    target_dir.mkdir(parents=True, exist_ok=True)

    providers: dict[str, str] = {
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
            providers.update(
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
            vision = vision or LocalVisionProvider()
            agent = agent or LocalAgentProvider()

    storage_impl = storage or get_storage_provider(cfg)
    stt_impl = stt or get_stt_provider(cfg, storage=storage_impl)
    vision_impl = vision or get_vision_provider(cfg)
    agent_impl = agent or get_agent_provider(cfg)

    with log_stage(
        logger,
        "pipeline",
        provider=f"{providers['stt']}+{providers['vision']}+{providers['agent']}",
    ) as meta:
        audio_path = extract_audio(video_path, target_dir)
        frames = extract_frames(
            video_path,
            target_dir,
            interval_s=cfg.frame_interval_s,
            max_frames=cfg.max_frames,
        )

        for idx, (_, frame_path) in enumerate(frames, start=1):
            _with_fallback(
                cfg.allow_fallback,
                "frames",
                lambda fp=frame_path, i=idx: storage_impl.upload_file(
                    fp, key=f"jobs/{job_id}/frames/{i:04d}.jpg"
                ),
                lambda fp=frame_path, i=idx: LocalStorageProvider(cfg.data_dir).upload_file(
                    fp, key=f"jobs/{job_id}/frames/{i:04d}.jpg"
                ),
                providers,
                "storage",
            )

        segments = _with_fallback(
            cfg.allow_fallback,
            "stt",
            lambda: stt_impl.transcribe(audio_path, job_id=job_id),
            lambda: LocalWhisperSTTProvider(cfg).transcribe(audio_path, job_id=job_id),
            providers,
            "stt",
        )

        vision_result = _with_fallback(
            cfg.allow_fallback,
            "vision",
            lambda: vision_impl.analyze_frames(frames, job_id=job_id),
            lambda: LocalVisionProvider().analyze_frames(frames, job_id=job_id),
            providers,
            "vision",
        )

        recipe = _with_fallback(
            cfg.allow_fallback,
            "agent",
            lambda: agent_impl.synthesize_recipe(
                segments=segments,
                events=vision_result.events,
                job_id=job_id,
                providers=providers,
            ),
            lambda: LocalAgentProvider().synthesize_recipe(
                segments=segments,
                events=vision_result.events,
                job_id=job_id,
                providers=providers,
            ),
            providers,
            "agent",
        )

        with log_stage(logger, "recipe", provider=providers["storage"]) as rmeta:
            recipe_json = recipe.model_dump_json(indent=2)
            json_path = target_dir / "recipe.json"
            json_path.write_text(recipe_json, encoding="utf-8")
            html_path = write_recipe_html(recipe, target_dir / "recipe.html")
            _with_fallback(
                cfg.allow_fallback,
                "recipe",
                lambda: storage_impl.upload_bytes(
                    recipe_json.encode("utf-8"),
                    key=f"jobs/{job_id}/recipe.json",
                    content_type="application/json",
                ),
                lambda: LocalStorageProvider(cfg.data_dir).upload_bytes(
                    recipe_json.encode("utf-8"),
                    key=f"jobs/{job_id}/recipe.json",
                    content_type="application/json",
                ),
                providers,
                "storage",
            )
            rmeta["json_path"] = str(json_path)
            rmeta["html_path"] = str(html_path)

        meta["segments"] = len(segments)
        meta["frames"] = len(frames)
        meta["events"] = len(vision_result.events)
        meta["steps"] = len(recipe.steps)
        meta["uncertainties"] = sum(len(s.uncertainties) for s in recipe.steps) + sum(
            len(i.uncertainties) for i in recipe.ingredients
        )

    return recipe
