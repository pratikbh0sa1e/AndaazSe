"""Local inference must preserve evidence, cancellation and monotonic job progress."""

from threading import Event

import pytest

from andaaz.api.jobs import JobCancelled
from andaaz.config import Settings
from andaaz.errors import InputError
from andaaz.logging_conf import stage_checkpoint, stage_listener_context
from andaaz.pipeline import _analyze, _resolve_providers
from andaaz.providers.base import VisionResult
from andaaz.schemas import Segment, VisualEvent
from andaaz.utils.correlation import get_job_id, job_context


@pytest.fixture
def local(tmp_path):
    cfg = Settings(
        data_dir=tmp_path,
        stt_provider="local",
        vision_provider="local",
        storage_provider="local",
        agent_provider="local",
        llm_provider="local",
        local_vision_mode="ollama",
        local_parallel_inference=True,
        whisper_device="cpu",
    )
    providers = _resolve_providers(cfg, None, None, None, None)
    return tmp_path / "audio.wav", [(1.0, tmp_path / "frame.jpg")], cfg, providers, "testjob"


def test_local_inference_overlaps_and_forwards_job_context(local, monkeypatch):
    providers = local[3]
    started = Event()
    done = Event()
    stages = []
    event = VisualEvent(timestamp=1, description="Carrots", confidence=0.6)
    segment = Segment(start=0, end=2, text="Gajar")

    def stt(*args, **kwargs):
        stage_checkpoint("stt")
        assert started.wait(3)
        stage_checkpoint("stt")
        return [segment]

    def vision(*args, **kwargs):
        assert get_job_id() == "testjob"
        stage_checkpoint("vision")
        started.set()
        assert done.wait(3)
        stage_checkpoint("vision")
        return VisionResult(events=[event])

    def progress(stage):
        stages.append(stage)
        if stage == "vision":
            done.set()

    monkeypatch.setattr(providers.stt, "transcribe", stt)
    monkeypatch.setattr(providers.vision, "analyze_frames", vision)
    with job_context("testjob"), stage_listener_context(progress):
        segments, result = _analyze(*local)
    assert stages == ["stt", "stt", "vision", "vision"]
    assert segments == [segment] and result.events == [event]
    assert providers.labels["vision"].startswith("local (ollama:")


@pytest.mark.parametrize("failure", [JobCancelled, InputError])
def test_stopped_speech_ends_vision_worker(local, monkeypatch, failure):
    providers = local[3]
    started = Event()
    stopped = Event()

    def stt(*args, **kwargs):
        assert started.wait(3)
        if failure is JobCancelled:
            raise JobCancelled
        return []

    def vision(*args, **kwargs):
        started.set()
        try:
            for _ in range(300):
                stage_checkpoint("vision")
                stopped.wait(0.01)
            pytest.fail("Vision did not stop after speech exited")
        finally:
            stopped.set()

    monkeypatch.setattr(providers.stt, "transcribe", stt)
    monkeypatch.setattr(providers.vision, "analyze_frames", vision)
    with pytest.raises(failure):
        _analyze(*local)
    assert stopped.is_set()


@pytest.mark.parametrize("setting", ["opt_out", "gpu", "stub", "audio_only"])
def test_serial_modes_skip_vision_on_empty_speech(local, monkeypatch, setting):
    _, frames, cfg, providers, _ = local
    if setting == "opt_out":
        cfg.local_parallel_inference = False
    elif setting == "gpu":
        cfg.whisper_device = "mps"
    elif setting == "stub":
        providers.vision.model = None
    else:
        frames.clear()
    monkeypatch.setattr(providers.stt, "transcribe", lambda *a, **kw: [])
    monkeypatch.setattr(providers.vision, "analyze_frames", lambda *a, **kw: pytest.fail())
    with pytest.raises(InputError):
        _analyze(*local)
