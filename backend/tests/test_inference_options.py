"""Offline tests for the optional batch decoder and the local vision frame budget."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from andaaz.config import Settings
from andaaz.providers.stt_local import LocalWhisperSTTProvider
from andaaz.providers.vision_local import select_frames
from andaaz.schemas import Segment


@pytest.mark.parametrize(
    "key,value",
    [
        ("whisper_batch_size", 0),
        ("whisper_batch_size", 33),
        ("whisper_beam_size", 0),
        ("local_vision_frame_budget", -1),
    ],
)
def test_invalid_inference_limits(key, value):
    with pytest.raises(ValidationError):
        Settings(**{key: value})


def test_batch_decoder_is_job_local_and_preserves_alignment(monkeypatch, tmp_path):
    model = Mock()
    wrapper = Mock()
    word = SimpleNamespace(start=2.0, end=2.3, word="दूध", probability=0.88)
    seg = SimpleNamespace(start=2.0, end=2.3, text="दूध", words=[word])
    wrapper.return_value.transcribe.return_value = ([seg], SimpleNamespace(language="hi"))
    monkeypatch.setitem(
        sys.modules, "faster_whisper", SimpleNamespace(BatchedInferencePipeline=wrapper)
    )
    provider = LocalWhisperSTTProvider(
        Settings(
            whisper_device="mps",
            whisper_batch_size=8,
            whisper_beam_size=2,
            whisper_word_timestamps=True,
        )
    )
    monkeypatch.setattr(provider, "_get_model", Mock(return_value=model))
    for job in ("a", "b"):
        result = provider.transcribe(tmp_path / "audio.wav", job)
        assert result[0].words[0].confidence == 0.88
        assert result[0].start == 2.0 and result[0].end == 2.3
    assert wrapper.call_count == 2
    wrapper.assert_called_with(model=model)
    options = wrapper.return_value.transcribe.call_args.kwargs
    assert options["batch_size"] == 8 and options["beam_size"] == 2
    assert options["word_timestamps"] and not options["without_timestamps"]


def test_failed_gpu_batch_retries_unbatched_cpu(monkeypatch, tmp_path):
    wrapper = Mock(side_effect=MemoryError())
    monkeypatch.setitem(
        sys.modules, "faster_whisper", SimpleNamespace(BatchedInferencePipeline=wrapper)
    )
    cpu = Mock()
    cpu.transcribe.return_value = ([SimpleNamespace(start=0, end=1, text="दूध")], None)
    provider = LocalWhisperSTTProvider(Settings(whisper_device="mps", whisper_batch_size=8))
    monkeypatch.setattr(provider, "_get_model", Mock(side_effect=[Mock(), cpu]))
    assert provider.transcribe(tmp_path / "audio.wav", "fallback")[0].text == "दूध"
    assert wrapper.call_count == 1
    assert "batch_size" not in cpu.transcribe.call_args.kwargs


def test_frame_budget_preserves_timestamps_and_prioritizes_vague_additions():
    frames = [(float(i), Path(f"{i}.jpg")) for i in range(9)]
    speech = [
        Segment(start=0, end=1, text="Add salt."),
        Segment(start=2, end=3, text="थोड़ा घी डालें।"),
        Segment(start=3, end=4, text="Add sugar."),
    ]
    assert select_frames(frames, 0, speech) == frames
    assert select_frames(frames, 9, speech) == frames
    assert select_frames(frames, 3, speech) == [frames[i] for i in (2, 3, 7)]
    assert select_frames(frames, 3, []) == [frames[i] for i in (1, 4, 7)]
    assert select_frames([], 3, speech) == []
