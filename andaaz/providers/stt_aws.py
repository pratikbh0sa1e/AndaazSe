"""Amazon Transcribe speech-to-text provider."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from andaaz.config import Settings
from andaaz.errors import ProviderError, map_boto_error
from andaaz.logging_conf import get_logger, log_stage
from andaaz.providers.base import StorageProvider
from andaaz.schemas import Segment

logger = get_logger("providers.stt_aws")


def parse_transcribe_items(
    payload: dict[str, Any],
    pause_threshold_s: float = 0.8,
    max_segment_s: float = 15.0,
) -> list[Segment]:
    """Group Amazon Transcribe word-level items into Segments by pauses or max duration."""
    items = payload.get("results", {}).get("items", [])
    segments: list[Segment] = []

    tokens: list[str] = []
    seg_start: float | None = None
    seg_end: float = 0.0

    def flush() -> None:
        nonlocal tokens, seg_start, seg_end
        if tokens and seg_start is not None:
            text = " ".join(tokens).replace(" ,", ",").replace(" .", ".").replace(" ?", "?")
            segments.append(Segment(start=seg_start, end=seg_end, text=text.strip()))
        tokens = []
        seg_start = None
        seg_end = 0.0

    for item in items:
        item_type = item.get("type")
        alts = item.get("alternatives") or []
        content = str(alts[0].get("content", "")).strip() if alts else ""
        if not content:
            continue

        if item_type == "punctuation":
            if tokens:
                tokens[-1] = f"{tokens[-1]}{content}"
            continue

        start_s = float(item.get("start_time", seg_end))
        end_s = float(item.get("end_time", start_s))

        if seg_start is None:
            seg_start = start_s
            seg_end = end_s
            tokens.append(content)
            continue

        gap = start_s - seg_end
        duration = end_s - seg_start
        if gap > pause_threshold_s or duration >= max_segment_s:
            flush()
            seg_start = start_s
            seg_end = end_s
            tokens.append(content)
        else:
            seg_end = end_s
            tokens.append(content)

    flush()
    return segments


class AWSTranscribeProvider:
    """Speech-to-text using Amazon Transcribe backed by S3."""

    name = "aws"

    def __init__(
        self,
        settings: Settings,
        storage: StorageProvider,
        client: Any | None = None,
        poll_interval_s: float = 5.0,
        max_wait_s: float = 300.0,
    ) -> None:
        self.settings = settings
        self.storage = storage
        self._client = client or boto3.client("transcribe", region_name=settings.aws_region)
        self.poll_interval_s = poll_interval_s
        self.max_wait_s = max_wait_s

    def transcribe(self, audio_path: Path, job_id: str) -> list[Segment]:
        """Upload audio to S3, run Transcribe job, and parse word-level output."""
        audio_key = f"jobs/{job_id}/audio.wav"
        output_key = f"jobs/{job_id}/transcribe.json"
        transcribe_job_name = f"andaaz-{job_id}"

        with log_stage(logger, "stt", provider=self.name, job_name=transcribe_job_name) as meta:
            media_uri = self.storage.upload_file(audio_path, audio_key)

            params: dict[str, Any] = {
                "TranscriptionJobName": transcribe_job_name,
                "Media": {"MediaFileUri": media_uri},
                "MediaFormat": "wav",
                "OutputBucketName": self.settings.andaaz_bucket,
                "OutputKey": output_key,
            }
            if self.settings.transcribe_mode == "hi":
                params["LanguageCode"] = "hi-IN"
            elif self.settings.transcribe_mode == "multi":
                params["IdentifyMultipleLanguages"] = True
                params["LanguageOptions"] = self.settings.language_options_list
            else:
                params["IdentifyLanguage"] = True
                if self.settings.language_options_list:
                    params["LanguageOptions"] = self.settings.language_options_list

            try:
                self._client.start_transcription_job(**params)
            except (ClientError, BotoCoreError) as exc:
                raise map_boto_error("transcribe", exc) from exc

            logger.info(
                "transcribe_job_started",
                extra={
                    "stage": "stt",
                    "provider": self.name,
                    "extra_data": {
                        "transcribe_job_name": transcribe_job_name,
                        "mode": self.settings.transcribe_mode,
                    },
                },
            )

            deadline = time.monotonic() + self.max_wait_s
            while True:
                try:
                    resp = self._client.get_transcription_job(
                        TranscriptionJobName=transcribe_job_name
                    )
                except (ClientError, BotoCoreError) as exc:
                    raise map_boto_error("transcribe", exc) from exc

                job = resp["TranscriptionJob"]
                status = job["TranscriptionJobStatus"]
                if status == "COMPLETED":
                    break
                if status == "FAILED":
                    reason = job.get("FailureReason", "Unknown failure")
                    raise ProviderError(
                        service="transcribe",
                        code="TranscriptionFailed",
                        retryable=False,
                        message=reason,
                    )
                if time.monotonic() >= deadline:
                    raise ProviderError(
                        service="transcribe",
                        code="JobTimeout",
                        retryable=True,
                        message=(
                            f"Transcribe job {transcribe_job_name} timed out "
                            f"after {self.max_wait_s}s"
                        ),
                    )
                time.sleep(self.poll_interval_s)

            raw_json = self.storage.get_bytes(output_key)
            payload = json.loads(raw_json.decode("utf-8"))
            segments = parse_transcribe_items(payload)
            meta["segments"] = len(segments)
            meta["transcribe_job_name"] = transcribe_job_name
            return segments
