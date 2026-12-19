"""Local Whisper speech-to-text provider (offline/fallback)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from andaaz.config import Settings
from andaaz.errors import ProviderError
from andaaz.logging_conf import get_logger, log_stage
from andaaz.schemas import Segment

logger = get_logger("providers.stt_local")

DEFAULT_BEAM_SIZE = 5
DEFAULT_VAD_PARAMETERS: dict[str, float | int] = {
    "threshold": 0.3,
    "min_silence_duration_ms": 300,
    "speech_pad_ms": 400,
}


class LocalWhisperSTTProvider:
    """Offline STT using faster-whisper with model cached on the class."""

    name = "local"
    _model_cache: ClassVar[dict[tuple[str, str, str], Any]] = {}

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @classmethod
    def _get_model(cls, model_name: str, device: str) -> Any:
        compute_type = "int8" if device == "cpu" else "float16"
        key = (model_name, device, compute_type)
        if key not in cls._model_cache:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise ProviderError(
                    service="stt_local",
                    code="FasterWhisperNotInstalled",
                    retryable=False,
                    message="Install optional extra 'local' for faster-whisper.",
                ) from exc
            cls._model_cache[key] = WhisperModel(
                model_name, device=device, compute_type=compute_type
            )
        return cls._model_cache[key]

    def transcribe(
        self,
        audio_path: Path,
        job_id: str,  # noqa: ARG002 - STTProvider signature
    ) -> list[Segment]:
        """Transcribe audio locally using cached Whisper model."""
        model_name = self.settings.whisper_model
        device = self.settings.whisper_device
        compute_type = "int8" if device == "cpu" else "float16"
        with log_stage(
            logger,
            "stt",
            provider=self.name,
            model=model_name,
            device=device,
            compute_type=compute_type,
        ) as meta:
            model = self._get_model(model_name, device)
            raw_segments, info = model.transcribe(
                str(audio_path),
                beam_size=DEFAULT_BEAM_SIZE,
                vad_filter=True,
                vad_parameters=DEFAULT_VAD_PARAMETERS,
                word_timestamps=True,
            )
            segments = [
                Segment(start=float(s.start), end=float(s.end), text=str(s.text).strip())
                for s in raw_segments
                if str(s.text).strip()
            ]
            meta["segments"] = len(segments)
            meta["language"] = getattr(info, "language", None)
            return segments
