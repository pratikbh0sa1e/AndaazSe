"""Persistent SQLite job tracking and stage progress state."""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
from pathlib import Path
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


class JobCancelled(Exception):
    """Cooperative stop at the next pipeline checkpoint."""


class JobStore:
    """Persist transitions atomically. Terminal states cannot be overwritten."""

    def __init__(self, path: Path | None = None) -> None:
        self._lock = Lock()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path or ":memory:", check_same_thread=False)
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, status TEXT, stage TEXT, recipe TEXT, error TEXT,
                owner INTEGER)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS media_access (
                job_id TEXT PRIMARY KEY REFERENCES jobs(id), digest BLOB NOT NULL)""")
            owners = self.db.execute(
                "SELECT DISTINCT owner FROM jobs WHERE status IN ('queued','running')"
            ).fetchall()
            for (pid,) in owners:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    self.db.execute(
                        "UPDATE jobs SET status='failed', error='Worker stopped. Retry upload.' "
                        "WHERE owner=? AND status IN ('queued','running')",
                        (pid,),
                    )
                except PermissionError:
                    continue

    def create(self, job_id: str, media_token: str | None = None) -> JobRecord:
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO jobs VALUES (?, 'queued','queued',NULL,NULL,?)", (job_id, os.getpid())
            )
            if media_token:
                self.db.execute(
                    "INSERT INTO media_access VALUES (?,?)",
                    (job_id, hashlib.sha256(media_token.encode()).digest()),
                )
        return JobRecord(job_id=job_id)

    def can_stream(self, job_id: str, media_token: str) -> bool:
        with self._lock:
            row = self.db.execute(
                "SELECT digest FROM media_access WHERE job_id=?", (job_id,)
            ).fetchone()
        return row is not None and secrets.compare_digest(
            row[0], hashlib.sha256(media_token.encode()).digest()
        )

    def get(self, job_id: str) -> JobRecord | None:
        with self._lock:
            row = self.db.execute(
                "SELECT status,stage,recipe,error FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
        if row is None:
            return None
        status, stage, recipe, error = row
        return JobRecord(
            job_id=job_id,
            status=status,
            stage=stage,
            error=error,
            recipe=Recipe.model_validate_json(recipe) if recipe else None,
        )

    def _update(self, job_id: str, fields: str, *values: str) -> bool:
        with self._lock, self.db:
            cursor = self.db.execute(
                f"UPDATE jobs SET {fields} WHERE id=? AND status IN ('queued','running')",
                (*values, job_id),
            )
            return cursor.rowcount > 0

    def set_running(self, job_id: str) -> None:
        if not self._update(job_id, "status='running'"):
            raise JobCancelled

    def set_stage(self, job_id: str, stage: str) -> None:
        if not self._update(job_id, "stage=?", stage):
            raise JobCancelled

    def set_done(self, job_id: str, recipe: Recipe) -> None:
        self._update(job_id, "status='done',stage='done',recipe=?", recipe.model_dump_json())

    def set_failed(self, job_id: str, error: str) -> None:
        self._update(job_id, "status='failed',error=?", error)

    def cancel(self, job_id: str) -> None:
        self._update(job_id, "status='failed',stage='cancelled',error='Cancelled by user'")
