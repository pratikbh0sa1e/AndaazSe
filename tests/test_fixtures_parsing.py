"""Fixture-based parsing tests for Amazon Transcribe JSON and Bedrock vision responses."""

from __future__ import annotations

import json
from pathlib import Path

from andaaz.config import Settings
from andaaz.providers.stt_aws import parse_transcribe_items
from andaaz.providers.vision_aws import AWSBedrockVisionProvider
from andaaz.utils.vague import find_vague_terms

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_transcribe_fixture() -> None:
    payload = json.loads((FIXTURES / "transcribe_sample.json").read_text(encoding="utf-8"))
    segments = parse_transcribe_items(payload, pause_threshold_s=0.8)
    assert len(segments) == 2
    assert segments[0].text == "Kadhai mein thoda sa ghee daal do."
    assert segments[1].text == "Jab ghee garam ho jaye toh gajar andaza se daal ke bhuno."
    assert find_vague_terms(segments[0].text) == ["thoda"]
    assert find_vague_terms(segments[1].text) == ["andaza"]


def test_parse_bedrock_vision_fixture(tmp_path: Path) -> None:
    frame = tmp_path / "frame_0001.jpg"
    frame.write_bytes(b"fake-jpeg-bytes")
    raw_resp = json.loads((FIXTURES / "bedrock_vision_sample.json").read_text(encoding="utf-8"))

    class FixtureBedrock:
        def converse(self, **kwargs):
            return raw_resp

    settings = Settings(
        andaaz_bucket="b",
        bedrock_llm_model_id="m1",
        bedrock_vision_model_id="m2",
    )
    provider = AWSBedrockVisionProvider(settings=settings, client=FixtureBedrock())
    result = provider.analyze_frames([(0.0, frame)], job_id="fix01")

    assert result.n_failed_frames == 0
    assert result.input_tokens == 412
    assert result.output_tokens == 68
    assert len(result.events) == 1
    ev = result.events[0]
    assert "kadhai" in ev.description.lower()
    assert "ghee" in ev.ingredients_seen
    assert "ghee shimmering lightly" in ev.cues
