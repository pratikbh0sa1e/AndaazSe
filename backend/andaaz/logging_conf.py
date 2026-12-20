"""Structured JSON logging with correlation job_id and stage timing."""

from __future__ import annotations

import json
import logging
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal  # Any: arbitrary JSON extra metadata values

from andaaz.utils.correlation import get_job_id

if TYPE_CHECKING:
    from andaaz.config import Settings

StageName = Literal["pipeline", "stt", "frames", "vision", "agent", "recipe"]

_stage_listener_var: ContextVar[Callable[[str], None] | None] = ContextVar(
    "stage_listener",
    default=None,
)


@contextmanager
def stage_listener_context(
    callback: Callable[[str], None],
) -> Iterator[Callable[[str], None] | None]:
    """Bind a stage callback and expose the previous listener for nested scopes."""
    previous = _stage_listener_var.get()
    token = _stage_listener_var.set(callback)
    try:
        yield previous
    finally:
        _stage_listener_var.reset(token)


_STANDARD_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "taskName",
        "stage",
        "provider",
        "duration_ms",
        "extra_data",
    }
)


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created, tz=UTC).isoformat()
        extra_payload: dict[str, Any] = {}
        raw_extra = getattr(record, "extra_data", None)
        if isinstance(raw_extra, dict):
            extra_payload.update(raw_extra)

        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                extra_payload[key] = value

        if record.exc_info:
            extra_payload["exception"] = self.formatException(record.exc_info)

        payload = {
            "ts": ts,
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "job_id": get_job_id(),
            "stage": getattr(record, "stage", None),
            "provider": getattr(record, "provider", None),
            "duration_ms": getattr(record, "duration_ms", None),
            "extra": extra_payload or None,
        }
        return json.dumps(payload, default=str, ensure_ascii=False)


def get_logger(name: str) -> logging.Logger:
    """Return a logger namespaced under andaaz.<module>."""
    if name.startswith("andaaz."):
        return logging.getLogger(name)
    short = name.rsplit(".", 1)[-1]
    return logging.getLogger(f"andaaz.{short}")


def setup_logging(
    level: str = "INFO",
    log_file: Path | str = Path("logs/andaaz.log"),
    max_bytes: int = 5_242_880,
    backup_count: int = 3,
) -> logging.Logger:
    """Configure root andaaz logger for stdout and rotating file JSON output."""
    root = logging.getLogger("andaaz")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.propagate = False

    # Avoid duplicate handlers on repeated setup calls.
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    formatter = JsonFormatter()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    return root


def configure_logging(settings: Settings) -> logging.Logger:
    """Configure Andaaz Se structured logging from a Settings object."""
    return setup_logging(
        level=settings.log_level,
        log_file=settings.log_file,
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )


def stage_checkpoint(stage: StageName) -> None:
    """Notify the job store so long local stages can stop between units of work."""
    listener = _stage_listener_var.get()
    if listener is not None and stage != "pipeline":
        listener(stage)


@contextmanager
def log_stage(
    logger: logging.Logger,
    stage: StageName,
    provider: str | None = None,
    **initial_extra: Any,
) -> Iterator[dict[str, Any]]:
    """Log stage start and end with elapsed duration_ms and collected metadata."""
    meta: dict[str, Any] = dict(initial_extra)
    stage_checkpoint(stage)
    logger.info(
        f"{stage}_start",
        extra={"stage": stage, "provider": provider, "extra_data": meta or None},
    )
    start = time.perf_counter()
    try:
        yield meta
    except Exception as exc:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        meta["error"] = type(exc).__name__
        logger.error(
            f"{stage}_failed",
            extra={
                "stage": stage,
                "provider": provider,
                "duration_ms": duration_ms,
                "extra_data": meta,
            },
        )
        raise
    else:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            f"{stage}_end",
            extra={
                "stage": stage,
                "provider": provider,
                "duration_ms": duration_ms,
                "extra_data": meta or None,
            },
        )
