"""Amazon Transcribe speech-to-text provider."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any  # Any: accepts injected/stubbed boto3 transcribe client & raw AWS JSON

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from andaaz.config import Settings
from andaaz.errors import ProviderError, map_boto_error
from andaaz.logging_conf import get_logger, log_stage
from andaaz.providers.base import StorageProvider
from andaaz.schemas import Segment, Word

logger = get_logger("providers.stt_aws")


def _flush_segment(
    segments: list[Segment],
    tokens: list[str],
    words: list[Word],
    seg_start: float | None,
    seg_end: float,
) -> None:
    if tokens and seg_start is not None:
        text = " ".join(tokens).replace(" ,", ",").replace(" .", ".").replace(" ?", "?")
        segments.append(Segment(start=seg_start, end=seg_end, text=text.strip(), words=list(words)))


def parse_transcribe_items(
    payload: dict[str, Any],
    pause_threshold_s: float = 0.8,
    max_segment_s: float = 15.0,
) -> list[Segment]:
    """Group Amazon Transcribe word-level items into Segments with Word timestamps."""
    items = payload.get("results", {}).get("items", [])
    segments: list[Segment] = []
    tokens: list[str] = []
    words: list[Word] = []
    seg_start: float | None = None
    seg_end: float = 0.0

    for item in items:
        alternatives = item.get("alternatives") or []
        content = str(alternatives[0].get("content", "")).strip() if alternatives else ""
        if not content:
            continue

        if item.get("type") == "punctuation":
            if tokens:
                tokens[-1] = f"{tokens[-1]}{content}"
            if words:
                words[-1].text = f"{words[-1].text}{content}"
            continue

        start_s = float(item.get("start_time", seg_end))
        end_s = max(start_s, float(item.get("end_time", start_s)))
        raw_conf = alternatives[0].get("confidence")
        conf = float(raw_conf) if raw_conf is not None else None
        should_split = seg_start is not None and (
            (start_s - seg_end) > pause_threshold_s or (end_s - seg_start) >= max_segment_s
        )
        if should_split:
            _flush_segment(segments, tokens, words, seg_start, seg_end)
            tokens = []
            words = []
            seg_start = None

        if seg_start is None:
            seg_start = start_s
        seg_end = end_s
        tokens.append(content)
        words.append(Word(start=start_s, end=end_s, text=content, confidence=conf))

    _flush_segment(segments, tokens, words, seg_start, seg_end)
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

    def _build_transcribe_params(
        self,
        transcribe_job_name: str,
        media_uri: str,
        output_key: str,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "TranscriptionJobName": transcribe_job_name,
            "Media": {"MediaFileUri": media_uri},
            "MediaFormat": "wav",
            "OutputBucketName": self.settings.andaaz_bucket,
            "OutputKey": output_key,
        }
        # Why: hi-IN handles Hinglish code-switching more reliably than auto-language detection.
        if self.settings.transcribe_mode == "hi":
            params["LanguageCode"] = "hi-IN"
        elif self.settings.transcribe_mode == "multi":
            params["IdentifyMultipleLanguages"] = True
            params["LanguageOptions"] = self.settings.language_options_list
        else:
            params["IdentifyLanguage"] = True
            if self.settings.language_options_list:
                params["LanguageOptions"] = self.settings.language_options_list
        return params

    def _poll_until_complete(self, transcribe_job_name: str) -> None:
        deadline = time.monotonic() + self.max_wait_s
        while True:
            try:
                resp = self._client.get_transcription_job(TranscriptionJobName=transcribe_job_name)
            except (ClientError, BotoCoreError) as exc:
                raise map_boto_error("transcribe", exc) from exc

            job = resp["TranscriptionJob"]
            status = job["TranscriptionJobStatus"]
            if status == "COMPLETED":
                return
            if status == "FAILED":
                raise ProviderError(
                    service="transcribe",
                    code="TranscriptionFailed",
                    retryable=False,
                    message=str(job.get("FailureReason", "Unknown failure")),
                )
            if time.monotonic() >= deadline:
                raise ProviderError(
                    service="transcribe",
                    code="JobTimeout",
                    retryable=True,
                    message=(
                        f"Transcribe job {transcribe_job_name} timed out after {self.max_wait_s}s"
                    ),
                )
            time.sleep(self.poll_interval_s)

    def transcribe(self, audio_path: Path, job_id: str) -> list[Segment]:
        """Upload audio to S3, run Transcribe job, and parse word-level output."""
        audio_key = f"jobs/{job_id}/audio.wav"
        output_key = f"jobs/{job_id}/transcribe.json"
        transcribe_job_name = f"andaaz-{job_id}"

        with log_stage(logger, "stt", provider=self.name, job_name=transcribe_job_name) as meta:
            media_uri = self.storage.upload_file(audio_path, audio_key)
            params = self._build_transcribe_params(transcribe_job_name, media_uri, output_key)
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
            self._poll_until_complete(transcribe_job_name)
            payload = json.loads(self.storage.get_bytes(output_key).decode("utf-8"))
            segments = parse_transcribe_items(payload)
            meta["segments"] = len(segments)
            meta["transcribe_job_name"] = transcribe_job_name
            return segments
