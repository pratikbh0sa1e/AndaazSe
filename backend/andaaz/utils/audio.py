"""Audio extraction utilities using ffmpeg."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from andaaz.errors import ProviderError
from andaaz.logging_conf import get_logger

logger = get_logger("utils.audio")


def resolve_ffmpeg() -> str:
    """Locate the ffmpeg executable from PATH or bundled imageio-ffmpeg.

    Raises:
        ProviderError: If neither system ffmpeg nor imageio-ffmpeg is available.
    """
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as exc:
        raise ProviderError(
            service="audio",
            code="FFmpegNotFound",
            retryable=False,
            message="Neither system ffmpeg nor imageio-ffmpeg is available.",
        ) from exc


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def get_video_duration_seconds(video_path: Path) -> float | None:
    """Return media duration in seconds via ffmpeg metadata, or None if unavailable."""
    try:
        ffmpeg_exe = resolve_ffmpeg()
    except ProviderError:
        return None
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(video_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    match = _DURATION_RE.search(proc.stderr or "")
    if not match:
        return None
    hours, mins, secs = int(match.group(1)), int(match.group(2)), float(match.group(3))
    return hours * 3600.0 + mins * 60.0 + secs


def extract_audio(video_path: Path, out_dir: Path) -> Path:
    """Extract 16kHz mono PCM WAV audio from a video file."""
    if not video_path.exists():
        raise ProviderError(
            service="audio",
            code="VideoNotFound",
            retryable=False,
            message=f"Video file does not exist: {video_path}",
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    audio_path = out_dir / "audio.wav"
    ffmpeg_exe = resolve_ffmpeg()

    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(audio_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not audio_path.exists():
        raise ProviderError(
            service="audio",
            code="FFmpegFailed",
            retryable=False,
            message=proc.stderr.strip()[-400:],
        )

    size_bytes = audio_path.stat().st_size
    logger.info(
        "audio_extracted",
        extra={
            "stage": "stt",
            "extra_data": {"audio_path": str(audio_path), "bytes": size_bytes},
        },
    )
    return audio_path
