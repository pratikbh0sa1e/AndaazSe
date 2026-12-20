"""Tests for GeminiVisionProvider using a mocked httpx client (no network/keys)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from andaaz.config import Settings
from andaaz.errors import ProviderError
from andaaz.providers.factory import get_vision_provider
from andaaz.providers.vision_gemini import GeminiVisionProvider


class _FakeResp:
    def __init__(self, status_code: int, body: dict[str, object]) -> None:
        self.status_code = status_code
        self._body = body

    def json(self) -> dict[str, object]:
        return self._body


def test_factory_selects_gemini_vision() -> None:
    settings = Settings(
        stt_provider="local",
        vision_provider="gemini",
        llm_provider="gemini",
        storage_provider="local",
        agent_provider="strands",
        gemini_api_key="test-key",
    )
    assert get_vision_provider(settings).name == "gemini"


def test_gemini_vision_skips_single_failure_and_orders_events(tmp_path: Path) -> None:
    f1 = tmp_path / "f1.jpg"
    f2 = tmp_path / "f2.jpg"
    f1.write_bytes(b"img1")
    f2.write_bytes(b"img2")

    class _MockClient:
        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            del url, headers
            prompt = str(json["contents"][0]["parts"][1]["text"])  # type: ignore[index]
            if "0.0s" in prompt:
                raise RuntimeError("corrupt frame")
            payload = {
                "description": "Carrots simmering in milk",
                "ingredients_seen": ["carrots", "milk"],
                "actions": ["simmering"],
                "cues": ["gentle bubbles"],
            }
            return _FakeResp(
                200,
                {
                    "candidates": [
                        {"content": {"parts": [{"text": __import__("json").dumps(payload)}]}}
                    ],
                    "usageMetadata": {"promptTokenCount": 150, "candidatesTokenCount": 40},
                },
            )

    settings = Settings(
        vision_provider="gemini",
        gemini_api_key="FAKE-KEY",
        vision_max_workers=2,
    )
    res = GeminiVisionProvider(settings=settings, http_client=_MockClient()).analyze_frames(
        [(0.0, f1), (8.0, f2)],
        job_id="gv01",
    )
    assert res.n_failed_frames == 1
    assert len(res.events) == 1
    assert res.events[0].timestamp == 8.0
    assert res.input_tokens == 150
    assert res.output_tokens == 40


def test_gemini_vision_batches_multiple_frames_into_single_call(tmp_path: Path) -> None:
    frames = []
    for idx in range(5):
        fp = tmp_path / f"f{idx}.jpg"
        fp.write_bytes(f"img{idx}".encode())
        frames.append((float(idx * 8), fp))

    post_calls = 0

    class _BatchClient:
        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            nonlocal post_calls
            del url, headers, json
            post_calls += 1
            batch_payload = [
                {
                    "frame_index": idx,
                    "description": f"Frame {idx} action",
                    "ingredients_seen": ["carrots"],
                    "actions": ["cooking"],
                    "utensils": ["cooker"],
                    "portion_cue": None,
                    "cues": ["steam"],
                }
                for idx in range(5)
            ]
            return _FakeResp(
                200,
                {
                    "candidates": [
                        {"content": {"parts": [{"text": __import__("json").dumps(batch_payload)}]}}
                    ],
                    "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 120},
                },
            )

    settings = Settings(vision_provider="gemini", gemini_api_key="FAKE-KEY")
    res = GeminiVisionProvider(settings=settings, http_client=_BatchClient()).analyze_frames(
        frames, job_id="gv_batch"
    )
    assert post_calls == 1
    assert res.n_failed_frames == 0
    assert len(res.events) == 5
    assert [e.timestamp for e in res.events] == [0.0, 8.0, 16.0, 24.0, 32.0]
    assert res.output_tokens == 120


def test_gemini_vision_aborts_on_403_and_retries_503(monkeypatch, tmp_path: Path) -> None:
    f1 = tmp_path / "f1.jpg"
    f1.write_bytes(b"img1")

    class _ForbiddenClient:
        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            del url, headers, json
            return _FakeResp(403, {"error": "forbidden"})

    settings = Settings(vision_provider="gemini", gemini_api_key="FAKE-KEY")
    with pytest.raises(ProviderError, match="HTTP_403"):
        GeminiVisionProvider(settings=settings, http_client=_ForbiddenClient()).analyze_frames(
            [(0.0, f1)],
            job_id="gv02",
        )

    calls = 0

    class _FlakyClient:
        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            nonlocal calls
            del url, headers, json
            calls += 1
            if calls == 1:
                return _FakeResp(503, {"error": "busy"})
            return _FakeResp(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": json_dumps_event()},
                                ]
                            }
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 20},
                },
            )

    def json_dumps_event() -> str:
        return json.dumps({"description": "Peeling carrots", "cues": ["red carrots"]})

    monkeypatch.setattr("time.sleep", lambda _s: None)
    res = GeminiVisionProvider(settings=settings, http_client=_FlakyClient()).analyze_frames(
        [(0.0, f1)],
        job_id="gv03",
    )
    assert calls == 2
    assert len(res.events) == 1
