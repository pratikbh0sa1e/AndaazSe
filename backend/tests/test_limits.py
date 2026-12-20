"""Tests for public API rate limiting, video duration checks, and concurrency cap."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from andaaz.api.limits import SlidingWindowLimiter
from andaaz.api.main import create_app
from andaaz.config import Settings
from andaaz.errors import RateLimitError
from andaaz.schemas import Recipe, RecipeStep


def _fake_recipe(job_id: str) -> Recipe:
    return Recipe(
        name="Test Recipe",
        steps=[RecipeStep(step_number=1, instruction="Stir", spoken="Chala lo")],
        job_id=job_id,
    )


def test_sliding_window_limiter_enforces_per_ip_quota() -> None:
    limiter = SlidingWindowLimiter(max_requests=2, window_seconds=60.0)
    limiter.check("1.2.3.4")
    limiter.check("1.2.3.4")
    with pytest.raises(RateLimitError) as exc_info:
        limiter.check("1.2.3.4")
    assert exc_info.value.retry_after_s >= 1
    # Different IP has its own bucket.
    limiter.check("5.6.7.8")


def test_upload_rate_limit_returns_429_with_retry_after(tmp_path: Path) -> None:
    cfg = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="local",
        storage_provider="local",
        agent_provider="local",
        data_dir=tmp_path / "data",
        out_dir=tmp_path / "out",
        log_file=tmp_path / "logs" / "andaaz.log",
        rate_limit_enabled=True,
        upload_rate_limit_per_min=2,
    )
    app = create_app(
        settings=cfg,
        process_fn=lambda _v, _o, _s: _fake_recipe("rate12345678"),
    )
    client = TestClient(app)

    for _ in range(2):
        r = client.post(
            "/api/process",
            files={"file": ("clip.mp4", b"fake-mp4-bytes", "video/mp4")},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert r.status_code == 200

    blocked = client.post(
        "/api/process",
        files={"file": ("clip.mp4", b"fake-mp4-bytes", "video/mp4")},
        headers={"X-Forwarded-For": "203.0.113.10"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json()["error"]["type"] == "RateLimitError"


def test_video_duration_limit_rejects_long_clips_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("andaaz.api.main.get_video_duration_seconds", lambda _p: 195.0)
    cfg = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="local",
        storage_provider="local",
        agent_provider="local",
        data_dir=tmp_path / "data",
        out_dir=tmp_path / "out",
        log_file=tmp_path / "logs" / "andaaz.log",
        max_video_seconds=120,
    )
    app = create_app(
        settings=cfg,
        process_fn=lambda _v, _o, _s: _fake_recipe("dur123456789"),
    )
    client = TestClient(app)

    resp = client.post(
        "/api/process",
        files={"file": ("long.mp4", b"fake-mp4-bytes", "video/mp4")},
    )
    assert resp.status_code == 400
    assert "exceeds maximum allowed 120s" in resp.json()["error"]["message"]
    uploads_dir = tmp_path / "data" / "uploads"
    assert list(uploads_dir.glob("*")) == []
