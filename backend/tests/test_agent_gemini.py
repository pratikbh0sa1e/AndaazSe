"""Tests for GeminiAgentProvider using a mocked httpx client (no network/keys)."""

from __future__ import annotations

import json

import pytest

from andaaz.config import Settings
from andaaz.errors import ConfigError
from andaaz.providers.agent_gemini import GeminiAgentProvider
from andaaz.providers.factory import get_agent_provider
from andaaz.schemas import Segment


class _FakeResp:
    def __init__(self, status_code: int, body: dict[str, object]) -> None:
        self.status_code = status_code
        self._body = body

    def json(self) -> dict[str, object]:
        return self._body


def test_factory_selects_gemini_agent() -> None:
    settings = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="gemini",
        storage_provider="local",
        agent_provider="gemini",
        gemini_api_key="test-key",
    )
    provider = get_agent_provider(settings)
    assert provider.name == "gemini"


def test_gemini_missing_key_raises_config_error(monkeypatch) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    settings = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="gemini",
        storage_provider="local",
        agent_provider="gemini",
        gemini_api_key="",
    )
    with pytest.raises(ConfigError, match="GEMINI_API_KEY"):
        GeminiAgentProvider(settings=settings).synthesize_recipe(
            segments=[Segment(start=0.0, end=2.0, text="Thoda ghee daalo.")],
            events=[],
            job_id="g01",
            providers={"agent": "gemini"},
        )


def test_gemini_uses_header_auth_and_retries_invalid_json() -> None:
    seen_headers: list[dict[str, str]] = []
    seen_urls: list[str] = []

    valid_recipe = json.dumps(
        {
            "name": "Dadi's Gajar Ka Halwa",
            "servings": "4",
            "intro": [],
            "ingredients": [
                {
                    "item": "Ghee",
                    "qty": "thoda",
                    "quantity_kind": "vague",
                    "quantity_text": "thoda",
                }
            ],
            "tools": ["kadhai"],
            "steps": [
                {
                    "step_number": 1,
                    "instruction": "Heat ghee in the kadhai.",
                    "spoken": "Thoda sa ghee daalo.",
                    "start": 0.0,
                    "end": 3.0,
                    "cues": [],
                    "uncertainties": [],
                }
            ],
            "notes": [],
        }
    )

    class _MockClient:
        def __init__(self) -> None:
            self.calls = 0

        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            del json
            self.calls += 1
            seen_urls.append(url)
            seen_headers.append(headers)
            text = "not valid json" if self.calls == 1 else valid_recipe
            return _FakeResp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": text}]}}],
                    "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 80},
                },
            )

    settings = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="gemini",
        storage_provider="local",
        agent_provider="gemini",
        gemini_api_key="FAKE-GEMINI-SECRET",
        gemini_model="gemini-3.5-flash-lite",
    )
    recipe = GeminiAgentProvider(settings=settings, http_client=_MockClient()).synthesize_recipe(
        segments=[Segment(start=0.0, end=3.0, text="Thoda sa ghee daalo.")],
        events=[],
        job_id="g02",
        providers={"stt": "local", "vision": "local", "agent": "gemini"},
    )
    assert len(seen_headers) == 2
    assert seen_headers[0]["x-goog-api-key"] == "FAKE-GEMINI-SECRET"
    assert "FAKE-GEMINI-SECRET" not in seen_urls[0]
    assert recipe.name == "Dadi's Gajar Ka Halwa"
    assert recipe.ingredients[0].uncertainties[0].term == "thoda"
    assert recipe.steps[0].uncertainties[0].term == "thoda"


def test_gemini_retries_when_steps_under_cover_long_transcript() -> None:
    calls = 0
    sparse = json.dumps(
        {
            "name": "Sparse",
            "ingredients": [],
            "steps": [{"step_number": 1, "instruction": "Peel.", "spoken": "Peel"}],
        }
    )
    full = json.dumps(
        {
            "name": "Full Halwa",
            "ingredients": [{"item": "Gajar", "qty": "1 kg", "quantity_kind": "exact"}],
            "steps": [
                {"step_number": 1, "instruction": "Wash carrots.", "spoken": "s1"},
                {"step_number": 2, "instruction": "Cook in cooker.", "spoken": "s2"},
                {"step_number": 3, "instruction": "Add milk and sugar.", "spoken": "s3"},
            ],
        }
    )

    class _MockClient:
        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            nonlocal calls
            del url, headers, json
            calls += 1
            return _FakeResp(
                200,
                {
                    "candidates": [
                        {"content": {"parts": [{"text": sparse if calls == 1 else full}]}}
                    ],
                    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 50},
                },
            )

    segs = [Segment(start=float(i), end=float(i + 1), text=f"Step {i}") for i in range(8)]
    settings = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="gemini",
        storage_provider="local",
        agent_provider="gemini",
        gemini_api_key="FAKE-KEY",
    )
    recipe = GeminiAgentProvider(settings=settings, http_client=_MockClient()).synthesize_recipe(
        segments=segs,
        events=[],
        job_id="g03",
        providers={"agent": "gemini"},
    )
    assert calls == 2
    assert len(recipe.steps) == 3


def test_gemini_retries_on_http_503(monkeypatch) -> None:
    calls = 0
    ok_recipe = json.dumps(
        {
            "name": "Recovered Halwa",
            "ingredients": [],
            "steps": [{"step_number": 1, "instruction": "Cook.", "spoken": "Pakao."}],
        }
    )

    class _FlakyClient:
        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            nonlocal calls
            del url, headers, json
            calls += 1
            if calls == 1:
                return _FakeResp(503, {"error": {"message": "overloaded"}})
            return _FakeResp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": ok_recipe}]}}],
                    "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 30},
                },
            )

    monkeypatch.setattr("time.sleep", lambda _s: None)
    settings = Settings(
        stt_provider="local",
        vision_provider="local",
        llm_provider="gemini",
        storage_provider="local",
        agent_provider="gemini",
        gemini_api_key="FAKE-KEY",
    )
    recipe = GeminiAgentProvider(settings=settings, http_client=_FlakyClient()).synthesize_recipe(
        segments=[Segment(start=0.0, end=2.0, text="Pakao.")],
        events=[],
        job_id="g503",
        providers={"agent": "gemini"},
    )
    assert calls == 2
    assert recipe.name == "Recovered Halwa"
