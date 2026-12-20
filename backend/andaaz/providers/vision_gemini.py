"""Google Gemini multimodal vision provider for sampled cooking frames."""

from __future__ import annotations

import base64
import json
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any  # Any: accepts optional injected httpx client for offline tests

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from andaaz.config import Settings
from andaaz.errors import ConfigError, ProviderError
from andaaz.logging_conf import get_logger, log_stage
from andaaz.providers.agent_gemini import GEMINI_API_BASE, _resolve_api_key
from andaaz.providers.base import VisionResult
from andaaz.schemas import VisualEvent
from andaaz.utils.correlation import submit_with_context

logger = get_logger("providers.vision_gemini")

_SYSTEMATIC_HTTP_CODES = frozenset({"HTTP_400", "HTTP_401", "HTTP_403", "HTTP_404"})
_REQUEST_TIMEOUT_S = 60.0
_BATCH_SIZE = 8


def _is_retryable_vision(exc: BaseException) -> bool:
    return isinstance(exc, ProviderError) and exc.retryable


def _parse_vision_json(raw_text: str, timestamp: float, frame_path: Path) -> VisualEvent:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(line for line in lines if not line.strip().startswith("```")).strip()
    try:
        data = json.loads(cleaned)
        return VisualEvent(
            timestamp=timestamp,
            description=str(data.get("description", "")).strip() or cleaned[:240],
            frame_path=str(frame_path),
            ingredients_seen=[str(x) for x in data.get("ingredients_seen", [])],
            actions=[str(x) for x in data.get("actions", [])],
            utensils=data.get("utensils", []),
            portion_cue=data.get("portion_cue"),
            cues=[str(x) for x in data.get("cues", [])],
        )
    except Exception:
        return VisualEvent(
            timestamp=timestamp,
            description=cleaned[:400],
            frame_path=str(frame_path),
        )


def _parse_batch_json(
    raw_text: str,
    batch: list[tuple[float, Path]],
) -> list[VisualEvent] | None:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(line for line in lines if not line.strip().startswith("```")).strip()
    try:
        items = json.loads(cleaned)
    except Exception:
        return None
    if not isinstance(items, list):
        return None

    by_idx: dict[int, dict[str, Any]] = {}
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("frame_index"), int):
            by_idx[int(item["frame_index"])] = item

    events: list[VisualEvent] = []
    for idx, (ts, path) in enumerate(batch):
        data = by_idx.get(idx)
        if data is None and idx < len(items) and isinstance(items[idx], dict):
            data = items[idx]
        if data is None:
            return None
        events.append(
            VisualEvent(
                timestamp=ts,
                description=str(data.get("description", "")).strip() or "cooking frame",
                frame_path=str(path),
                ingredients_seen=[str(x) for x in data.get("ingredients_seen", [])],
                actions=[str(x) for x in data.get("actions", [])],
                utensils=[str(x) for x in data.get("utensils", [])],
                portion_cue=data.get("portion_cue"),
                cues=[str(x) for x in data.get("cues", [])],
            )
        )
    return events


class GeminiVisionProvider:
    """Analyze sampled JPEG frames concurrently using Google Gemini REST vision."""

    name = "gemini"

    def __init__(self, settings: Settings, http_client: Any | None = None) -> None:
        self.settings = settings
        self._http_client = http_client

    @retry(
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception(_is_retryable_vision),
        reraise=True,
    )
    def _post_gemini(self, api_key: str, payload: dict[str, Any]) -> tuple[str, int, int]:
        url = f"{GEMINI_API_BASE}/{self.settings.gemini_model}:generateContent"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        try:
            if self._http_client is not None:
                resp = self._http_client.post(url, headers=headers, json=payload)
            else:
                with httpx.Client(timeout=_REQUEST_TIMEOUT_S) as client:
                    resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(
                service="gemini_vision",
                code=type(exc).__name__,
                retryable=True,
                message="Gemini vision HTTP request failed.",
            ) from exc

        if resp.status_code >= 400:
            raise ProviderError(
                service="gemini_vision",
                code=f"HTTP_{resp.status_code}",
                retryable=resp.status_code == 429 or resp.status_code >= 500,
                message=f"Gemini vision returned HTTP {resp.status_code}.",
            )

        body = resp.json()
        candidates = body.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
        usage = body.get("usageMetadata") or {}
        return (
            text,
            int(usage.get("promptTokenCount", 0)),
            int(usage.get("candidatesTokenCount", 0)),
        )

    def _analyze_bytes(
        self,
        api_key: str,
        image_bytes: bytes,
        timestamp: float,
    ) -> tuple[str, int, int]:
        prompt = (
            f"Analyze this cooking video frame at {timestamp:.1f}s. "
            "Return ONLY a JSON object with keys: "
            '"description" (concise visual summary), '
            '"ingredients_seen" (list of strings), '
            '"actions" (list of strings), '
            '"utensils" (array of visible utensils), '
            '"portion_cue" (e.g. "spoon half full" or null, never infer grams), '
            '"cues" (list of visual/sensory cues like color, steam, texture, oil shimmer).'
        )
        b64_img = base64.b64encode(image_bytes).decode("ascii")
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inlineData": {"mimeType": "image/jpeg", "data": b64_img}},
                        {"text": prompt},
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 400,
                "responseMimeType": "application/json",
            },
        }
        return self._post_gemini(api_key, payload)

    def _analyze_batch(
        self,
        api_key: str,
        batch: list[tuple[float, Path]],
    ) -> tuple[list[VisualEvent], int, int, int]:
        parts: list[dict[str, Any]] = []
        for idx, (ts, path) in enumerate(batch):
            b64_img = base64.b64encode(path.read_bytes()).decode("ascii")
            parts.append({"text": f"Frame {idx} (timestamp {ts:.1f}s):"})
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_img}})
        parts.append(
            {
                "text": (
                    f"Analyze all {len(batch)} cooking video frames above. "
                    "Return ONLY a JSON array with one object per frame in order, "
                    'each having keys: "frame_index" (int 0..N-1), "description", '
                    '"ingredients_seen" (list), '
                    '"actions" (list), "utensils" (list), '
                    '"portion_cue" (e.g. "spoon half full" or null, never infer grams), '
                    '"cues" (list of visual/sensory cues).'
                )
            }
        )
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 300 * len(batch),
                "responseMimeType": "application/json",
            },
        }
        text, in_tok, out_tok = self._post_gemini(api_key, payload)
        parsed = _parse_batch_json(text, batch)
        if parsed is not None:
            return parsed, 0, in_tok, out_tok
        # Fallback to per-frame analysis if the model returned malformed batch JSON.
        return self._run_per_frame(api_key, batch)

    def _run_per_frame(
        self,
        api_key: str,
        frames: list[tuple[float, Path]],
    ) -> tuple[list[VisualEvent], int, int, int]:
        with ThreadPoolExecutor(max_workers=self.settings.vision_max_workers) as pool:
            futures = [
                submit_with_context(pool, self._analyze_one, api_key, ts, path)
                for ts, path in frames
            ]
            return self._collect_futures(frames, futures)

    def _analyze_one(
        self,
        api_key: str,
        timestamp: float,
        frame_path: Path,
    ) -> tuple[VisualEvent, int, int]:
        text, in_tok, out_tok = self._analyze_bytes(api_key, frame_path.read_bytes(), timestamp)
        return _parse_vision_json(text, timestamp, frame_path), in_tok, out_tok

    def _collect_futures(
        self,
        frames: list[tuple[float, Path]],
        futures: list[Future[tuple[VisualEvent, int, int]]],
    ) -> tuple[list[VisualEvent], int, int, int]:
        events: list[VisualEvent] = []
        n_failed = 0
        total_in = 0
        total_out = 0
        for (ts, path), fut in zip(frames, futures, strict=True):
            try:
                event, in_tok, out_tok = fut.result()
                events.append(event)
                total_in += in_tok
                total_out += out_tok
            except (ConfigError, ProviderError) as exc:
                if isinstance(exc, ConfigError) or exc.code in _SYSTEMATIC_HTTP_CODES:
                    raise
                n_failed += 1
                logger.error(
                    "vision_frame_failed",
                    extra={
                        "stage": "vision",
                        "provider": self.name,
                        "extra_data": {"timestamp": ts, "frame_path": str(path), "code": exc.code},
                    },
                )
            except Exception as exc:
                n_failed += 1
                logger.error(
                    "vision_frame_failed",
                    extra={
                        "stage": "vision",
                        "provider": self.name,
                        "extra_data": {
                            "timestamp": ts,
                            "frame_path": str(path),
                            "error": type(exc).__name__,
                        },
                    },
                )
        events.sort(key=lambda ev: ev.timestamp)
        return events, n_failed, total_in, total_out

    def analyze_frames(
        self,
        frames: list[tuple[float, Path]],
        job_id: str,  # noqa: ARG002 - satisfies VisionProvider protocol
    ) -> VisionResult:
        """Analyze frames with Gemini Vision (batched for >2 frames to avoid 429 rate limits)."""
        api_key = _resolve_api_key(self.settings)
        with log_stage(
            logger,
            "vision",
            provider=self.name,
            frames=len(frames),
            model_id=self.settings.gemini_model,
        ) as meta:
            if len(frames) <= 2:
                events, n_failed, total_in, total_out = self._run_per_frame(api_key, frames)
            else:
                events, n_failed, total_in, total_out = [], 0, 0, 0
                for start in range(0, len(frames), _BATCH_SIZE):
                    batch = frames[start : start + _BATCH_SIZE]
                    b_ev, b_fail, b_in, b_out = self._analyze_batch(api_key, batch)
                    events.extend(b_ev)
                    n_failed += b_fail
                    total_in += b_in
                    total_out += b_out
                events.sort(key=lambda ev: ev.timestamp)

            meta["events"] = len(events)
            meta["n_failed_frames"] = n_failed
            meta["input_tokens"] = total_in
            meta["output_tokens"] = total_out

        return VisionResult(
            events=events,
            n_failed_frames=n_failed,
            input_tokens=total_in,
            output_tokens=total_out,
        )
