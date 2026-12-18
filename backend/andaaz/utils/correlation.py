"""Correlation ID (job_id) propagation across sync and threaded execution."""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from typing import ParamSpec, TypeVar

T = TypeVar("T")
_P = ParamSpec("_P")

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


def submit_with_context(
    pool: ThreadPoolExecutor,
    fn: Callable[_P, T],
    *args: _P.args,
    **kwargs: _P.kwargs,
) -> Future[T]:
    """Submit a callable to a ThreadPoolExecutor preserving the caller's contextvars.

    Why: Python threads start with an empty context; capturing ``copy_context()`` on the
    submitting thread (before ``pool.submit``) ensures ``job_id`` and stage callbacks
    flow into worker logs.
    """
    ctx = contextvars.copy_context()

    def _run_in_copied_context() -> T:
        return ctx.run(fn, *args, **kwargs)

    return pool.submit(_run_in_copied_context)
