"""Offline frame analysis with an explicit zero-confidence fallback."""

from __future__ import annotations

import base64
import http.client
import io
import json
from pathlib import Path
from typing import Any

from PIL import Image

from andaaz.config import Settings
from andaaz.logging_conf import get_logger, log_stage, stage_checkpoint
from andaaz.providers.base import VisionResult
from andaaz.schemas import VisualEvent

logger = get_logger("providers.vision_local")
PROMPT = """Describe only visible cooking evidence. Return JSON with description (string),
cues, ingredients_seen, actions, utensils_visible (arrays of strings), portion_cue
(e.g. "spoon half full", or null). Identify the utensil being poured, never guess grams."""


def _request(route: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=60 if body else 2)
    try:
        connection.request(
            "POST" if body else "GET",
            route,
            json.dumps(body) if body else None,
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Ollama request failed")
        result = json.loads(response.read())
        if not isinstance(result, dict):
            raise ValueError("Expected JSON object")
        return result
    finally:
        connection.close()


class LocalVisionProvider:
    name = "local"
    confidence = 0.0

    def __init__(self, settings: Settings | None = None) -> None:
        self.model = (
            settings.local_vision_model
            if settings and settings.local_vision_mode == "ollama"
            else None
        )

    def _analyze(self, frames: list[tuple[float, Path]]) -> list[VisualEvent]:
        models = _request("/api/tags")["models"]
        if not any(m["name"] in (self.model, f"{self.model}:latest") for m in models):
            raise ValueError("Local model unavailable")
        events = []
        previous = None
        for ts, path in frames:
            stage_checkpoint("vision")
            with Image.open(path) as image:
                image.thumbnail((512, 512))
                rgb = image.convert("RGB")
                histogram = rgb.resize((64, 64)).histogram()
                if (
                    previous
                    and sum(abs(a - b) for a, b in zip(previous, histogram, strict=True))
                    < 0.04 * 2 * 64 * 64 * 3
                ):
                    continue
                previous = histogram
                buf = io.BytesIO()
                rgb.save(buf, "JPEG")
            payload = {
                "model": self.model,
                "prompt": PROMPT,
                "format": "json",
                "stream": False,
                "images": [base64.b64encode(buf.getvalue()).decode()],
            }
            data = json.loads(_request("/api/generate", payload)["response"])
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("description"), str)
                or not data["description"].strip()
            ):
                raise ValueError("Missing frame description")
            events.append(
                VisualEvent(
                    timestamp=ts,
                    frame_path=str(path),
                    confidence=0.6,
                    description=data["description"],
                    cues=data["cues"],
                    actions=data.get("actions", []),
                    ingredients_seen=data.get("ingredients_seen", []),
                    utensils=data["utensils_visible"],
                    portion_cue=data.get("portion_cue"),
                )
            )
        return events

    def analyze_frames(self, frames: list[tuple[float, Path]], job_id: str) -> VisionResult:  # noqa: ARG002
        with log_stage(logger, "vision", provider=self.name, frames=len(frames)) as meta:
            if self.model and frames:
                try:
                    events = self._analyze(frames)
                    meta.update(
                        events=len(events), confidence=0.6, skipped=len(frames) - len(events)
                    )
                    return VisionResult(events=events)
                except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
                    logger.warning("Local vision unavailable or invalid, using stub")
            meta.update(events=len(frames), confidence=0.0)
            return VisionResult(
                events=[
                    VisualEvent(
                        timestamp=ts,
                        frame_path=str(path),
                        confidence=0,
                        description=f"local stub at {ts:.1f}s (confidence=0.0, no visual analysis)",
                    )
                    for ts, path in frames
                ],
                n_failed_frames=len(frames) if self.model else 0,
            )
