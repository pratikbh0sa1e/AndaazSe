"""Local Whisper speech-to-text provider (offline/fallback)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from andaaz.config import Settings
from andaaz.errors import ProviderError
from andaaz.logging_conf import get_logger, log_stage
from andaaz.schemas import Segment

logger = get_logger("providers.stt_local")


class LocalWhisperSTTProvider:
    """Offline STT using faster-whisper with model cached on the class."""

    name = "local"
    _model_cache: ClassVar[dict[tuple[str, str], Any]] = {}

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @classmethod
    def _get_model(cls, model_name: str, device: str) -> Any:
        key = (model_name, device)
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
            cls._model_cache[key] = WhisperModel(model_name, device=device)
        return cls._model_cache[key]

    def transcribe(
        self,
        audio_path: Path,
        job_id: str,  # noqa: ARG002 - STTProvider signature
    ) -> list[Segment]:
        """Transcribe audio locally using cached Whisper model."""
        model_name = self.settings.whisper_model
        device = self.settings.whisper_device
        with log_stage(logger, "stt", provider=self.name, model=model_name, device=device) as meta:
            model = self._get_model(model_name, device)
            raw_segments, _ = model.transcribe(str(audio_path))
            segments = [
                Segment(start=float(s.start), end=float(s.end), text=str(s.text).strip())
                for s in raw_segments
                if str(s.text).strip()
            ]
            meta["segments"] = len(segments)
            return segments
