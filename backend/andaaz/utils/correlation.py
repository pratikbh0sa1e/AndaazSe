"""Correlation ID (job_id) propagation across sync and threaded execution."""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

T = TypeVar("T")

job_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("job_id", default=None)


def get_job_id() -> str | None:
    """Return the active job_id from the current context, if any."""
    return job_id_var.get()


def new_job_id() -> str:
    """Generate a short, URL-safe job identifier."""
    return uuid.uuid4().hex[:12]


@contextmanager
def job_context(job_id: str | None = None) -> Iterator[str]:
    """Bind a job_id to the current context for the duration of the block."""
    resolved = job_id or new_job_id()
    token = job_id_var.set(resolved)
    try:
        yield resolved
    finally:
        job_id_var.reset(token)


def submit_with_context(pool: Any, fn: Callable[..., T], *args: object, **kwargs: object) -> Any:
    """Submit a callable to a ThreadPoolExecutor preserving the caller's contextvars."""
    ctx = contextvars.copy_context()
    return pool.submit(ctx.run, fn, *args, **kwargs)
