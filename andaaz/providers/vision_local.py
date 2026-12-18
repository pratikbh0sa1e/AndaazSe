"""Local lightweight vision provider (offline/fallback)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from andaaz.logging_conf import get_logger, log_stage
from andaaz.providers.base import VisionResult
from andaaz.schemas import VisualEvent

logger = get_logger("providers.vision_local")


class LocalVisionProvider:
    """Offline frame inspector producing basic VisualEvents from sampled images."""

    name = "local"

    def analyze_frames(
        self,
        frames: list[tuple[float, Path]],
        job_id: str,
    ) -> VisionResult:
        """Inspect sampled frames locally without calling external vision APIs."""
        events: list[VisualEvent] = []
        with log_stage(logger, "vision", provider=self.name, frames=len(frames)) as meta:
            for ts, path in frames:
                with Image.open(path) as img:
                    w, h = img.size
                events.append(
                    VisualEvent(
                        timestamp=ts,
                        description=f"Captured cooking frame ({w}x{h}) at {ts:.1f}s",
                        frame_path=str(path),
                        cues=["visual check (offline mode)"],
                    )
                )
            meta["events"] = len(events)
        return VisionResult(events=events, n_failed_frames=0)
