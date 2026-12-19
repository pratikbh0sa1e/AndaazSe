"""End-to-end pipeline tests with fake providers, fake agent, and shared job_id logs."""

from __future__ import annotations

import json
from pathlib import Path

from andaaz.config import Settings
from andaaz.logging_conf import setup_logging
from andaaz.pipeline import process
from andaaz.providers.base import VisionResult
from andaaz.schemas import (
    DraftRecipe,
    Ingredient,
    Recipe,
    RecipeStep,
    Segment,
    VisualEvent,
    repair_uncertainties,
)
from andaaz.utils.correlation import job_context


class FakeStorage:
    name = "fake-storage"

    def __init__(self) -> None:
        self.uploaded: dict[str, bytes] = {}

    def upload_file(self, local_path: Path, key: str) -> str:
        self.uploaded[key] = local_path.read_bytes()
        return f"fake://{key}"

    def upload_bytes(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        self.uploaded[key] = data
        return f"fake://{key}"

    def get_bytes(self, key: str) -> bytes:
        return self.uploaded[key]


class FakeSTT:
    name = "fake-stt"

    def transcribe(self, audio_path: Path, job_id: str) -> list[Segment]:
        assert audio_path.exists()
        return [
            Segment(start=0.0, end=5.0, text="Thoda sa ghee kadhai mein daal do."),
        ]


class FakeVision:
    name = "fake-vision"

    def analyze_frames(self, frames: list[tuple[float, Path]], job_id: str) -> VisionResult:
        return VisionResult(
            events=[
                VisualEvent(
                    timestamp=0.0,
                    description="Heating ghee in kadhai",
                    frame_path=str(frames[0][1]) if frames else None,
                    cues=["ghee shimmering"],
                )
            ],
            n_failed_frames=0,
        )


class FakeAgent:
    name = "fake-agent"

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        draft = DraftRecipe(
            name="Dadi's Gajar Ka Halwa",
            servings="4",
            ingredients=[Ingredient(item="Ghee", qty="thoda sa")],
            tools=["kadhai"],
            steps=[
                RecipeStep(
                    step_number=1,
                    instruction="Heat ghee in the kadhai.",
                    spoken=segments[0].text,
                    start=0.0,
                    end=5.0,
                    cues=events[0].cues,
                )
            ],
            providers=providers,
            job_id=job_id,
        )
        return repair_uncertainties(draft)


def test_pipeline_end_to_end_with_fakes(monkeypatch, tmp_path: Path) -> None:
    log_file = tmp_path / "andaaz.log"
    setup_logging(level="INFO", log_file=log_file)

    video = tmp_path / "sample.mp4"
    video.write_bytes(b"fake-video")
    out_dir = tmp_path / "out"

    def fake_extract_audio(video_path: Path, out: Path) -> Path:
        out.mkdir(parents=True, exist_ok=True)
        audio = out / "audio.wav"
        audio.write_bytes(b"RIFF")
        return audio

    def fake_extract_frames(
        video_path: Path,
        out: Path,
        interval_s: int = 8,
        max_frames: int = 40,
    ) -> list[tuple[float, Path]]:
        frames_dir = out / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        frame = frames_dir / "frame_0001.jpg"
        frame.write_bytes(b"JPG")
        return [(0.0, frame)]

    monkeypatch.setattr("andaaz.pipeline.extract_audio", fake_extract_audio)
    monkeypatch.setattr("andaaz.pipeline.extract_frames", fake_extract_frames)

    settings = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="local",
        storage_provider="local",
        agent_provider="local",
        log_file=log_file,
    )
    storage = FakeStorage()

    with job_context("pipejob99"):
        recipe = process(
            video_path=video,
            out_dir=out_dir,
            settings=settings,
            storage=storage,
            stt=FakeSTT(),
            vision=FakeVision(),
            agent=FakeAgent(),
        )

    assert len(recipe.steps) >= 1
    total_unc = len(recipe.steps[0].uncertainties) + len(recipe.ingredients[0].uncertainties)
    assert total_unc >= 1
    assert (out_dir / "recipe.json").exists()
    assert (out_dir / "transcript.txt").exists()
    assert "Thoda sa ghee" in (out_dir / "transcript.txt").read_text(encoding="utf-8")
    html_text = (out_dir / "recipe.html").read_text(encoding="utf-8")
    assert "Providers:" in html_text
    assert "badge-low" in html_text
    assert "jobs/pipejob99/recipe.json" in storage.uploaded

    log_records = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    assert len(log_records) >= 2
    assert all(rec["job_id"] == "pipejob99" for rec in log_records)
