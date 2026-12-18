"""Video frame sampling, resizing, and JPEG encoding utilities."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image

from andaaz.errors import ProviderError
from andaaz.logging_conf import get_logger, log_stage
from andaaz.utils.audio import resolve_ffmpeg

logger = get_logger("utils.frames")


def _resize_and_compress(image_path: Path, max_edge: int = 1024, quality: int = 80) -> None:
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        width, height = rgb.size
        longest = max(width, height)
        if longest > max_edge:
            scale = max_edge / float(longest)
            new_size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
            rgb = rgb.resize(new_size, Image.Resampling.LANCZOS)
        rgb.save(image_path, format="JPEG", quality=quality, optimize=True)


def extract_frames(
    video_path: Path,
    out_dir: Path,
    interval_s: int = 8,
    max_frames: int = 40,
) -> list[tuple[float, Path]]:
    """Sample 1 frame every interval_s seconds (capped at max_frames) as <=1024px JPEGs."""
    if not video_path.exists():
        raise ProviderError(
            service="frames",
            code="VideoNotFound",
            retryable=False,
            message=f"Video file does not exist: {video_path}",
        )

    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for existing in frames_dir.glob("*.jpg"):
        existing.unlink()

    ffmpeg_exe = resolve_ffmpeg()
    pattern = str(frames_dir / "frame_%04d.jpg")

    with log_stage(logger, "frames", provider="ffmpeg", interval_s=interval_s) as meta:
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"fps=1/{max(1, interval_s)}",
            "-frames:v",
            str(max_frames),
            "-q:v",
            "2",
            pattern,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise ProviderError(
                service="frames",
                code="FFmpegFrameExtractFailed",
                retryable=False,
                message=proc.stderr.strip()[-400:],
            )

        raw_paths = sorted(frames_dir.glob("frame_*.jpg"))[:max_frames]
        results: list[tuple[float, Path]] = []
        total_bytes = 0
        for idx, path in enumerate(raw_paths):
            _resize_and_compress(path, max_edge=1024, quality=80)
            total_bytes += path.stat().st_size
            timestamp = float(idx * interval_s)
            results.append((timestamp, path))

        meta["frames"] = len(results)
        meta["total_bytes"] = total_bytes

    return results
