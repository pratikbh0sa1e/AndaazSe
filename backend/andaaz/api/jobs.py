"""Thread-safe in-memory job tracking and stage progress state."""

from __future__ import annotations

from threading import Lock
from typing import Literal

from pydantic import BaseModel

from andaaz.schemas import Recipe

JobStatus = Literal["queued", "running", "done", "failed"]


class JobRecord(BaseModel):
    """Serialized state of a single video processing job."""

    job_id: str
    status: JobStatus = "queued"
    stage: str = "queued"
    recipe: Recipe | None = None
    error: str | None = None


class JobStore:
    """Thread-safe store mapping job_id to JobRecord."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._jobs: dict[str, JobRecord] = {}

    def create(self, job_id: str) -> JobRecord:
        """Create and register a new queued job."""
        record = JobRecord(job_id=job_id, status="queued", stage="queued")
        with self._lock:
            self._jobs[job_id] = record
        return record.model_copy()

    def get(self, job_id: str) -> JobRecord | None:
        """Return a copy of the JobRecord if present."""
        with self._lock:
            rec = self._jobs.get(job_id)
            return rec.model_copy() if rec is not None else None

    def set_running(self, job_id: str) -> None:
        """Transition a job to running."""
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].status = "running"

    def set_stage(self, job_id: str, stage: str) -> None:
        """Update the current pipeline stage for a job."""
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].stage = stage

    def set_done(self, job_id: str, recipe: Recipe) -> None:
        """Mark a job done with its final validated Recipe."""
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].status = "done"
                self._jobs[job_id].stage = "done"
                self._jobs[job_id].recipe = recipe
                self._jobs[job_id].error = None

    def set_failed(self, job_id: str, error: str) -> None:
        """Mark a job failed with an error message so polling terminates."""
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].status = "failed"
                self._jobs[job_id].error = error
