"""Cross-platform CLI entrypoints mirroring Makefile targets for Windows `uv run`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from andaaz.config import Settings, load_settings
from andaaz.logging_conf import setup_logging
from andaaz.pipeline import process
from andaaz.utils.correlation import job_context


def cmd_test() -> None:
    """Run pytest test suite."""
    raise SystemExit(subprocess.call([sys.executable, "-m", "pytest", "-q", *sys.argv[1:]]))


def cmd_lint() -> None:
    """Run ruff check and format check."""
    rc1 = subprocess.call([sys.executable, "-m", "ruff", "check", "."])
    rc2 = subprocess.call([sys.executable, "-m", "ruff", "format", "--check", "."])
    raise SystemExit(rc1 or rc2)


def cmd_tail_logs() -> None:
    """Pretty-print the last 40 lines of logs/andaaz.log."""
    log_path = Path(os.environ.get("LOG_FILE", "logs/andaaz.log"))
    if not log_path.exists():
        print(f"No log file found at {log_path}")
        return
    lines = [
        line for line in log_path.read_text(encoding="utf-8").splitlines()[-40:] if line.strip()
    ]
    for line in lines:
        rec = json.loads(line)
        print(
            f"{rec.get('ts')} [{rec.get('level')}] {rec.get('logger')} "
            f"job={rec.get('job_id')} stage={rec.get('stage')} "
            f"provider={rec.get('provider')} dur={rec.get('duration_ms')}ms | "
            f"{rec.get('msg')} {rec.get('extra') or ''}"
        )


def cmd_pipeline() -> None:
    """Run the pipeline CLI."""
    from scripts.run_pipeline import main

    main(sys.argv[1:])


def cmd_demo_local() -> None:
    """Run local demo against data/sample.mp4 -> out/local-demo."""
    settings = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="local",
        storage_provider="local",
        agent_provider="local",
    )
    setup_logging(level=settings.log_level, log_file=settings.log_file)
    with job_context():
        recipe = process(
            video_path=Path("data/sample.mp4"),
            out_dir=Path("out/local-demo"),
            settings=settings,
        )
    print(f"Local demo complete: out/local-demo/recipe.html (job={recipe.job_id})")


def cmd_demo_aws() -> None:
    """Run AWS demo against data/sample.mp4 -> out/aws-demo."""
    settings = load_settings()
    setup_logging(level=settings.log_level, log_file=settings.log_file)
    with job_context():
        recipe = process(
            video_path=Path("data/sample.mp4"),
            out_dir=Path("out/aws-demo"),
            settings=settings,
        )
    print(f"AWS demo complete: out/aws-demo/recipe.html (job={recipe.job_id})")


def cmd_preflight() -> None:
    """Run AWS preflight checks (requires --i-want-aws)."""
    from scripts.preflight import main

    raise SystemExit(main(sys.argv[1:]))
