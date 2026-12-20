"""Offline frame analysis with an explicit zero-confidence fallback."""

from __future__ import annotations

import base64
import http.client
import io
import json
import re
from pathlib import Path
from typing import Any

from PIL import Image

from andaaz.config import Settings
from andaaz.logging_conf import get_logger, log_stage, stage_checkpoint
from andaaz.providers.agent_local import ingredient_labels
from andaaz.providers.base import VisionResult
from andaaz.providers.ollama import request as _request
from andaaz.schemas import Segment, VisualEvent
from andaaz.utils.vague import find_vague_terms

logger = get_logger("providers.vision_local")
PROMPT = """Describe only visible cooking evidence. Return JSON with description (string),
cues, ingredients_seen, actions, utensils_visible (arrays of strings), portion_cue
(e.g. "spoon half full", or null). Identify the utensil being poured, never guess grams."""


def select_frames(
    frames: list[tuple[float, Path]], budget: int, speech: list[Segment]
) -> list[tuple[float, Path]]:
    """Keep one observation per group of consecutive samples across the timeline."""
    if not budget or len(frames) <= budget:
        return frames

    additions = [
        (s.start, s.end, 2 if find_vague_terms(s.text) else 1)
        for s in speech
        if re.search(r"\b(?:pour|add|daal|dalo|milao)|डाल|मिला", s.text, re.I)
    ]
    chosen = []
    for i in range(budget):
        group = frames[i * len(frames) // budget : (i + 1) * len(frames) // budget]
        center = (group[0][0] + group[-1][0]) / 2

        def priority(frame: tuple[float, Path], middle: float = center) -> tuple[int, float]:
            ts = frame[0]
            score = max((w for start, end, w in additions if start <= ts < end), default=0)
            return score, -abs(ts - middle)

        chosen.append(max(group, key=priority))
    return chosen


def _caption(raw: str) -> dict[str, Any]:
    """Moondream follows caption prompts better than JSON. Never infer a fill level."""
    text = raw.strip()
    if len(text.split()) < 4 or text.startswith(("{", "[")):
        raise ValueError("Invalid frame caption")
    observed = re.split(r"\b(?:might|could|possibly|probably|likely)\b", text, flags=re.I)[0]
    return {
        "description": text[:400],
        "ingredients_seen": ingredient_labels(observed),
        "utensils_visible": re.findall(
            r"\b(?:spoon|pot|ladle|pan|glass|cup|cooker|bowl|knife|peeler|masher)\b", observed, re.I
        ),
        "actions": re.findall(r"\b(?:cutting|pouring|peeling|mashing|stirring)\b", observed, re.I),
        "cues": re.findall(r"\b(?:bubbling|steaming|golden brown|simmering)\b", observed, re.I),
    }


def _observe(model: str | None, image: str) -> dict[str, Any]:
    caption = (model or "").split(":")[0] == "moondream"
    payload: dict[str, Any] = {
        "model": model,
        "prompt": (
            "What is happening in this cooking video? Name the ingredients and utensils."
            if caption
            else PROMPT
        ),
        "stream": False,
        "images": [image],
        "options": {"temperature": 0, "num_predict": 200},
    }
    if not caption:
        payload["format"] = "json"
    raw = _request("/api/generate", payload)["response"]
    if not isinstance(raw, str):
        raise ValueError("Invalid response")
    if caption and not raw.lstrip().startswith("{"):
        return _caption(raw)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Invalid observation")
    return data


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
            data = _observe(self.model, base64.b64encode(buf.getvalue()).decode())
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
