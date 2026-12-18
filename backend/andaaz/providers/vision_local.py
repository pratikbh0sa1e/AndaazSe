"""Local stub vision provider (honest offline placeholder; no visual analysis)."""

from __future__ import annotations

from pathlib import Path

from andaaz.logging_conf import get_logger, log_stage
from andaaz.providers.base import VisionResult
from andaaz.schemas import VisualEvent

logger = get_logger("providers.vision_local")


class LocalVisionProvider:
    """Honest offline stub returning placeholder events with no visual claims."""

    name = "local"
    confidence = 0.0

    def analyze_frames(
        self,
        frames: list[tuple[float, Path]],
        job_id: str,  # noqa: ARG002 - VisionProvider signature
    ) -> VisionResult:
        """Record sampled frame timestamps without performing visual analysis."""
        events: list[VisualEvent] = []
        with log_stage(logger, "vision", provider=self.name, frames=len(frames)) as meta:
            for ts, path in frames:
                events.append(
                    VisualEvent(
                        timestamp=ts,
                        description=f"local stub at {ts:.1f}s (confidence=0.0, no visual analysis)",
                        frame_path=str(path),
                        ingredients_seen=[],
                        actions=[],
                        cues=[],
                    )
                )
            meta["events"] = len(events)
            meta["confidence"] = self.confidence
        return VisionResult(events=events, n_failed_frames=0)
