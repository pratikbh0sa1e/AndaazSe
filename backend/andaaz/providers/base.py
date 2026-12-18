"""Protocol definitions for pluggable STT, Vision, Storage, and Agent providers."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from andaaz.schemas import Recipe, Segment, VisualEvent


class VisionResult(BaseModel):
    """Aggregated result from analyzing sampled video frames."""

    events: list[VisualEvent] = Field(default_factory=list)
    n_failed_frames: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


@runtime_checkable
class StorageProvider(Protocol):
    """Object/file storage abstraction."""

    name: str

    def upload_file(self, local_path: Path, key: str) -> str:
        """Upload a local file to storage and return its URI."""
        ...

    def upload_bytes(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Upload raw bytes to storage and return its URI."""
        ...

    def get_bytes(self, key: str) -> bytes:
        """Fetch raw bytes for a stored key."""
        ...


@runtime_checkable
class STTProvider(Protocol):
    """Speech-to-text transcription abstraction."""

    name: str

    def transcribe(self, audio_path: Path, job_id: str) -> list[Segment]:
        """Transcribe an audio file into timestamped Segments."""
        ...


@runtime_checkable
class VisionProvider(Protocol):
    """Frame-level visual analysis abstraction."""

    name: str

    def analyze_frames(
        self,
        frames: list[tuple[float, Path]],
        job_id: str,
    ) -> VisionResult:
        """Analyze timestamped frames and return ordered VisualEvents + usage."""
        ...


@runtime_checkable
class AgentProvider(Protocol):
    """Recipe synthesis agent abstraction."""

    name: str

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        """Synthesize a validated Recipe from transcript segments and visual events."""
        ...
