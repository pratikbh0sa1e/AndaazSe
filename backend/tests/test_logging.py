"""Tests for structured JSON logging and ContextVar job_id propagation."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from andaaz.logging_conf import get_logger, log_stage, setup_logging
from andaaz.utils.correlation import get_job_id, job_context, submit_with_context


def test_logging_job_id_in_context_and_threads(tmp_path: Path) -> None:
    log_file = tmp_path / "andaaz.log"
    setup_logging(level="INFO", log_file=log_file, max_bytes=1024 * 1024, backup_count=2)
    logger = get_logger("test_mod")

    def worker(idx: int) -> str | None:
        logger.info(f"worker_{idx}", extra={"stage": "vision", "provider": "aws"})
        return get_job_id()

    with job_context("job-xyz"):
        with log_stage(logger, "vision", provider="aws", frames=2) as meta:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [submit_with_context(pool, worker, i) for i in range(2)]
                results = [f.result() for f in futures]
            meta["events"] = 2

    assert results == ["job-xyz", "job-xyz"]
    lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    assert len(lines) >= 4
    assert all(entry["job_id"] == "job-xyz" for entry in lines)
    end_entry = [entry for entry in lines if entry["msg"] == "vision_end"][0]
    assert end_entry["stage"] == "vision"
    assert end_entry["provider"] == "aws"
    assert end_entry["duration_ms"] is not None
    assert end_entry["extra"]["events"] == 2
