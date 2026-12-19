"""Cross-platform CLI entrypoints mirroring Makefile targets for Windows `uv run`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from andaaz.config import BACKEND_ROOT, Settings, load_settings
from andaaz.logging_conf import configure_logging
from andaaz.pipeline import process
from andaaz.utils.correlation import job_context


def cmd_test() -> None:
    """Run pytest test suite."""
    raise SystemExit(
        subprocess.call(
            [sys.executable, "-m", "pytest", "-q", *sys.argv[1:]],
            cwd=BACKEND_ROOT,
        )
    )


def cmd_lint() -> None:
    """Run ruff check and format check."""
    rc1 = subprocess.call([sys.executable, "-m", "ruff", "check", "."], cwd=BACKEND_ROOT)
    rc2 = subprocess.call(
        [sys.executable, "-m", "ruff", "format", "--check", "."],
        cwd=BACKEND_ROOT,
    )
    raise SystemExit(rc1 or rc2)


def cmd_check() -> None:
    """Run full verification suite: ruff lint + format, mypy typecheck, and pytest."""
    checks = [
        [sys.executable, "-m", "ruff", "check", "."],
        [sys.executable, "-m", "ruff", "format", "--check", "."],
        [sys.executable, "-m", "mypy", "andaaz"],
        [sys.executable, "-m", "pytest", "-q"],
    ]
    for cmd in checks:
        rc = subprocess.call(cmd, cwd=BACKEND_ROOT)
        if rc != 0:
            raise SystemExit(rc)


def cmd_tail_logs() -> None:
    """Pretty-print the last 40 lines of logs/andaaz.log."""
    default_log = BACKEND_ROOT / "logs" / "andaaz.log"
    log_path = Path(os.environ.get("LOG_FILE", str(default_log)))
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
    configure_logging(settings)
    with job_context():
        recipe = process(
            video_path=settings.data_dir / "sample.mp4",
            out_dir=settings.out_dir / "local-demo",
            settings=settings,
        )
    out_html = settings.out_dir / "local-demo" / "recipe.html"
    print(f"Local demo complete: {out_html} (job={recipe.job_id})")


def cmd_demo_aws() -> None:
    """Run AWS demo against data/sample.mp4 -> out/aws-demo."""
    settings = load_settings()
    configure_logging(settings)
    with job_context():
        recipe = process(
            video_path=settings.data_dir / "sample.mp4",
            out_dir=settings.out_dir / "aws-demo",
            settings=settings,
        )
    print(
        f"AWS demo complete: {settings.out_dir / 'aws-demo' / 'recipe.html'} (job={recipe.job_id})"
    )


def cmd_preflight() -> None:
    """Run AWS preflight checks (requires --i-want-aws)."""
    from scripts.preflight import main

    raise SystemExit(main(sys.argv[1:]))


def cmd_serve() -> None:
    """Run FastAPI server with uvicorn on :8000 (serving frontend/dist if built)."""
    import uvicorn

    load_settings()
    uvicorn.run("andaaz.api.main:app", host="0.0.0.0", port=8000, reload=False)


def cmd_evidence() -> None:
    """Print and write AWS evidence for a job_id."""
    from scripts.aws_evidence import main

    raise SystemExit(main(sys.argv[1:]))


def cmd_eval() -> None:
    """Evaluate a Recipe JSON against a gold JSON and save out/eval.md."""
    from scripts.eval_pipeline import main

    raise SystemExit(main(sys.argv[1:]))
