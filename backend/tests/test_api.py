"""Tests for FastAPI endpoints, upload validation, error handling, and job lifecycle."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from andaaz.api.main import create_app
from andaaz.config import Settings
from andaaz.errors import ProviderError
from andaaz.logging_conf import get_logger, log_stage
from andaaz.schemas import Ingredient, Recipe, RecipeStep, Uncertainty
from andaaz.utils.correlation import get_job_id


def _make_settings(tmp_path: Path, max_upload_mb: int = 200) -> Settings:
    return Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="local",
        storage_provider="local",
        agent_provider="local",
        data_dir=tmp_path / "data",
        out_dir=tmp_path / "out",
        log_file=tmp_path / "logs" / "andaaz.log",
        max_upload_mb=max_upload_mb,
    )


def test_health_and_x_job_id_header(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path))
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert "X-Job-Id" in resp.headers
    body = resp.json()
    assert body["status"] == "ok"
    assert body["providers"]["stt"] == "local"


def test_upload_poll_done_and_recipe_endpoints(tmp_path: Path) -> None:
    logger = get_logger("test.api")
    recorded_paths: list[Path] = []

    def fake_process(video_path: Path, out_dir: Path, settings: Settings) -> Recipe:
        recorded_paths.append(video_path)
        job_id = get_job_id() or "job"
        for stage in ("frames", "stt", "vision", "agent", "recipe"):
            with log_stage(logger, stage, provider="local"):
                pass
        recipe = Recipe(
            name="Dadi's Halwa",
            servings="4",
            ingredients=[
                Ingredient(
                    item="Ghee",
                    qty="thoda sa",
                    uncertainties=[Uncertainty(term="thoda", confidence="low")],
                )
            ],
            tools=["kadhai"],
            steps=[
                RecipeStep(
                    step_number=1,
                    instruction="Heat ghee.",
                    spoken="Thoda sa ghee daalo.",
                    uncertainties=[Uncertainty(term="thoda", confidence="low")],
                )
            ],
            providers={"stt": "local", "vision": "local", "agent": "local"},
            job_id=job_id,
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "recipe.json").write_text(recipe.model_dump_json(), encoding="utf-8")
        return recipe

    app = create_app(settings=_make_settings(tmp_path), process_fn=fake_process)
    client = TestClient(app)

    resp = client.post(
        "/api/process",
        files={"file": ("../../evil_name.mp4", b"fake-mp4-bytes", "video/mp4")},
    )
    assert resp.status_code == 200
    job_id = resp.json()["job_id"]
    assert resp.headers.get("X-Job-Id") == job_id
    assert recorded_paths and recorded_paths[0].name == f"{job_id}.mp4"

    job_resp = client.get(f"/api/jobs/{job_id}")
    assert job_resp.status_code == 200
    assert job_resp.headers.get("X-Job-Id") == job_id
    assert job_resp.json()["status"] == "done"
    assert job_resp.json()["recipe"]["name"] == "Dadi's Halwa"

    source = client.get(f"/api/jobs/{job_id}/source", headers={"Range": "bytes=0-3"})
    assert source.status_code == 206 and source.content == b"fake"
    assert TestClient(app).get(f"/api/jobs/{job_id}/source").status_code == 404
    assert "HttpOnly" in resp.headers["set-cookie"]
    client.cookies.clear()
    assert client.get(f"/api/jobs/{job_id}/source").status_code == 404
    assert client.get("/api/jobs/aaaaaaaaaaaa/source").status_code == 404

    json_resp = client.get(f"/api/recipes/{job_id}")
    assert json_resp.status_code == 200
    assert json_resp.json()["job_id"] == job_id

    html_resp = client.get(f"/api/recipes/{job_id}/html")
    assert html_resp.status_code == 200
    assert "Dadi&#x27;s Halwa" in html_resp.text or "Dadi's Halwa" in html_resp.text


def test_bad_extension_returns_400_with_error_envelope(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path))
    client = TestClient(app)

    resp = client.post(
        "/api/process",
        files={"file": ("notes.txt", b"not a video", "text/plain")},
    )
    assert resp.status_code == 400
    assert "X-Job-Id" in resp.headers
    err = resp.json()["error"]
    assert err["type"] == "InputError"
    assert err["job_id"] == resp.headers["X-Job-Id"]


def test_oversize_upload_returns_400(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path, max_upload_mb=0))
    client = TestClient(app)

    resp = client.post(
        "/api/process",
        files={"file": ("clip.mp4", b"1234", "video/mp4")},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["type"] == "InputError"


def test_provider_failure_sets_job_failed(tmp_path: Path) -> None:
    def failing_process(video_path: Path, out_dir: Path, settings: Settings) -> Recipe:
        raise ProviderError(service="stt", code="Boom", retryable=False, message="STT crashed")

    app = create_app(settings=_make_settings(tmp_path), process_fn=failing_process)
    client = TestClient(app)

    resp = client.post(
        "/api/process",
        files={"file": ("clip.mp4", b"data", "video/mp4")},
    )
    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    job_resp = client.get(f"/api/jobs/{job_id}")
    assert job_resp.status_code == 200
    assert job_resp.json()["status"] == "failed"
    assert "STT crashed" in job_resp.json()["error"]


def test_direct_provider_error_returns_502(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path), dist_dir=tmp_path / "no_dist")

    @app.get("/api/boom")
    def boom() -> None:
        raise ProviderError(service="bedrock", code="ThrottlingException", retryable=True)

    client = TestClient(app)
    boom_resp = client.get("/api/boom")
    assert boom_resp.status_code == 502
    assert boom_resp.json()["error"]["type"] == "ProviderError"
    assert "X-Job-Id" in boom_resp.headers


def test_static_dist_serves_index(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html><body>Andaaz UI</body></html>", encoding="utf-8")

    app = create_app(settings=_make_settings(tmp_path), dist_dir=dist)
    client = TestClient(app)
    index_resp = client.get("/")
    assert index_resp.status_code == 200
    assert "Andaaz UI" in index_resp.text


def test_persistent_jobs_and_checkpoint_cancellation(tmp_path: Path) -> None:
    import pytest

    from andaaz.api.jobs import JobCancelled

    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg)
    store = app.state.job_store
    store.create("active")
    store.set_running("active")
    store.create("done")
    store.set_done("done", Recipe(name="Halwa"))
    client = TestClient(create_app(settings=cfg))
    assert client.get("/api/jobs/done").json()["recipe"]["name"] == "Halwa"
    assert client.post("/api/jobs/done/cancel").json()["status"] == "done"
    assert client.post("/api/jobs/missing/cancel").status_code == 404
    assert client.post("/api/jobs/active/cancel").json()["stage"] == "cancelled"
    with pytest.raises(JobCancelled):
        store.set_stage("active", "vision")
    store.set_done("active", Recipe(name="Late"))
    assert store.get("active").status == "failed"
