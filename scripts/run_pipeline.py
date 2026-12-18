"""Phase 2 CLI: video -> S3 -> Transcribe -> Bedrock vision -> raw segments & visual events."""

from __future__ import annotations

import argparse
from pathlib import Path

from andaaz.config import Settings, validate_startup
from andaaz.logging_conf import get_logger, log_stage, setup_logging
from andaaz.providers.factory import (
    get_storage_provider,
    get_stt_provider,
    get_vision_provider,
)
from andaaz.utils.audio import extract_audio
from andaaz.utils.correlation import job_context
from andaaz.utils.frames import extract_frames

logger = get_logger("scripts.run_pipeline")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Andaaz Se AWS vertical slice.")
    parser.add_argument("--video", required=True, type=Path, help="Path to input cooking video.")
    parser.add_argument(
        "--out",
        default=None,
        type=Path,
        help="Output directory for extracted audio/frames (default: out/<job_id>).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = Settings()
    setup_logging(
        level=settings.log_level,
        log_file=settings.log_file,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )

    with job_context() as job_id:
        out_dir = args.out or Path("out") / job_id
        out_dir.mkdir(parents=True, exist_ok=True)

        validate_startup(settings)
        storage = get_storage_provider(settings)
        stt = get_stt_provider(settings, storage=storage)
        vision = get_vision_provider(settings)

        with log_stage(logger, "pipeline", provider=f"{stt.name}+{vision.name}") as meta:
            audio_path = extract_audio(args.video, out_dir)
            frames = extract_frames(
                args.video,
                out_dir,
                interval_s=settings.frame_interval_s,
                max_frames=settings.max_frames,
            )
            for idx, (_, frame_path) in enumerate(frames, start=1):
                storage.upload_file(frame_path, key=f"jobs/{job_id}/frames/{idx:04d}.jpg")

            segments = stt.transcribe(audio_path, job_id=job_id)
            vision_result = vision.analyze_frames(frames, job_id=job_id)
            meta["segments"] = len(segments)
            meta["frames"] = len(frames)
            meta["events"] = len(vision_result.events)

        print(f"\n=== Job ID: {job_id} ===")
        print(f"\n--- Transcript Segments ({len(segments)}) ---")
        for seg in segments:
            print(f"[{seg.start:6.2f}s - {seg.end:6.2f}s] {seg.text}")

        print(
            f"\n--- Visual Events ({len(vision_result.events)}, "
            f"failed_frames={vision_result.n_failed_frames}) ---"
        )
        for ev in vision_result.events:
            print(f"[{ev.timestamp:6.2f}s] {ev.description} | cues={ev.cues}")


if __name__ == "__main__":
    main()
