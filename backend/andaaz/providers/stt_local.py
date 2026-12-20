"""Local Whisper speech-to-text provider (offline/fallback)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from andaaz.config import Settings
from andaaz.errors import ProviderError
from andaaz.logging_conf import get_logger, log_stage, stage_checkpoint
from andaaz.schemas import Segment, Word

logger = get_logger("providers.stt_local")

HINDI_CONTEXT = "आज हम भारतीय खाना बनाएंगे। सामग्री की मात्रा किलो, ग्राम, गिलास, कप और चम्मच में बताएं।"


class LocalWhisperSTTProvider:
    """Offline STT using faster-whisper with model cached on the class."""

    name = "local"
    _model_cache: ClassVar[dict[tuple[str, str, str], Any]] = {}

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @classmethod
    def _get_model(cls, model_name: str, device: str) -> Any:
        compute_type = "int8" if device == "cpu" else "auto" if device == "mps" else "float16"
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
        compute_type = "int8" if device == "cpu" else "auto" if device == "mps" else "float16"
        with log_stage(
            logger,
            "stt",
            provider=self.name,
            model=model_name,
            device=device,
            compute_type=compute_type,
            beam_size=self.settings.whisper_beam_size,
        ) as meta:
            try:
                return self._decode(audio_path, model_name, device, meta)
            except (ValueError, RuntimeError, OSError, MemoryError):
                if device != "mps":
                    raise
                logger.warning("MPS transcription unavailable, retrying on CPU")
                meta.update(device="cpu", compute_type="int8", fallback_used=True)
                return self._decode(audio_path, model_name, "cpu", meta)

    def _decode(
        self, audio_path: Path, model_name: str, device: str, meta: dict[str, Any]
    ) -> list[Segment]:
        model = self._get_model(model_name, device)
        batch_size = 1 if meta.get("fallback_used") else self.settings.whisper_batch_size
        meta["batch_size"] = batch_size
        options: dict[str, Any] = {}
        if batch_size > 1:
            try:
                from faster_whisper import BatchedInferencePipeline
            except ImportError as exc:
                raise ProviderError(
                    service="stt_local",
                    code="BatchDecoderUnavailable",
                    message="Install the locked local dependencies or set WHISPER_BATCH_SIZE=1.",
                ) from exc

            # The wrapper tracks timestamps across chunks. Share only the model across jobs.
            model = BatchedInferencePipeline(model=model)
            options.update(batch_size=batch_size, without_timestamps=False)
        # Keep beam size small and avoid propagating a bad segment into the next window.
        raw_segments, info = model.transcribe(
            str(audio_path),
            beam_size=self.settings.whisper_beam_size,
            vad_filter=True,
            word_timestamps=self.settings.whisper_word_timestamps,
            language=self.settings.whisper_language or None,
            condition_on_previous_text=False,
            temperature=0.0,
            chunk_length=12,
            repetition_penalty=1.1,
            no_repeat_ngram_size=4,
            initial_prompt=HINDI_CONTEXT if self.settings.whisper_language == "hi" else None,
            **options,
        )
        segments: list[Segment] = []
        for s in raw_segments:
            stage_checkpoint("stt")
            text = str(s.text).strip()
            if not text:
                continue
            raw_words = getattr(s, "words", None) or []
            words = [
                Word(
                    start=max(0.0, float(w.start)),
                    end=max(float(w.start), float(w.end)),
                    text=str(w.word).strip(),
                    confidence=float(w.probability)
                    if getattr(w, "probability", None) is not None
                    else None,
                )
                for w in raw_words
                if str(w.word).strip()
            ]
            segments.append(Segment(start=float(s.start), end=float(s.end), text=text, words=words))
        meta["segments"] = len(segments)
        meta["language"] = getattr(info, "language", None)
        return segments
