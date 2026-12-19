"""Amazon Bedrock (Claude) vision provider for sampled cooking frames."""

from __future__ import annotations

import json
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any  # Any: accepts optional injected/stubbed boto3 bedrock-runtime client

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from andaaz.config import Settings
from andaaz.errors import ProviderError, map_boto_error
from andaaz.logging_conf import get_logger, log_stage
from andaaz.providers.base import VisionResult
from andaaz.schemas import VisualEvent
from andaaz.utils.correlation import submit_with_context

logger = get_logger("providers.vision_aws")

# Why: Only transient Bedrock throttling/timeout errors should retry; bad credentials or
# invalid inference-profile IDs (e.g. bare ID vs apac./us. profile) must fail immediately.
_RETRYABLE_BEDROCK_CODES = frozenset(
    {
        "ThrottlingException",
        "ServiceUnavailableException",
        "ModelTimeoutException",
    }
)

_SYSTEMATIC_CODES = frozenset(
    {
        "AccessDeniedException",
        "UnrecognizedClientException",
        "ExpiredTokenException",
        "ValidationException",
        "ResourceNotFoundException",
    }
)


def _is_retryable_bedrock(exc: BaseException) -> bool:
    return isinstance(exc, ProviderError) and exc.code in _RETRYABLE_BEDROCK_CODES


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


class AWSBedrockVisionProvider:
    """Analyze video frames concurrently using Amazon Bedrock Converse API."""

    name = "aws"

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client or boto3.client("bedrock-runtime", region_name=settings.aws_region)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception(_is_retryable_bedrock),
        reraise=True,
    )
    def _converse_frame(self, image_bytes: bytes, timestamp: float) -> tuple[str, int, int]:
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
        try:
            resp = self._client.converse(
                modelId=self.settings.bedrock_vision_model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"image": {"format": "jpeg", "source": {"bytes": image_bytes}}},
                            {"text": prompt},
                        ],
                    }
                ],
                inferenceConfig={"maxTokens": 350, "temperature": 0.1},
            )
        except (ClientError, BotoCoreError) as exc:
            raise map_boto_error("bedrock", exc) from exc

        blocks = resp.get("output", {}).get("message", {}).get("content", [])
        text = "".join(block.get("text", "") for block in blocks if isinstance(block, dict))
        usage = resp.get("usage", {})
        return text, int(usage.get("inputTokens", 0)), int(usage.get("outputTokens", 0))

    def _analyze_one(self, timestamp: float, frame_path: Path) -> tuple[VisualEvent, int, int]:
        image_bytes = frame_path.read_bytes()
        text, in_tok, out_tok = self._converse_frame(image_bytes, timestamp)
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
            except ProviderError as exc:
                # Systematic failures (e.g. AccessDenied) abort the run; single-frame errors skip.
                if exc.code in _SYSTEMATIC_CODES:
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
        """Analyze frames in parallel and return timestamp-ordered VisualEvents."""
        with log_stage(
            logger,
            "vision",
            provider=self.name,
            frames=len(frames),
            model_id=self.settings.bedrock_vision_model_id,
        ) as meta:
            with ThreadPoolExecutor(max_workers=self.settings.vision_max_workers) as pool:
                futures = [
                    submit_with_context(pool, self._analyze_one, ts, path) for ts, path in frames
                ]
                events, n_failed, total_in, total_out = self._collect_futures(frames, futures)

            meta["events"] = len(events)
            meta["n_failed_frames"] = n_failed
            meta["bedrock_calls"] = len(frames)
            meta["input_tokens"] = total_in
            meta["output_tokens"] = total_out

        return VisionResult(
            events=events,
            n_failed_frames=n_failed,
            input_tokens=total_in,
            output_tokens=total_out,
        )
