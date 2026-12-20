"""Local quality, runtime fallback, and visual evidence regression coverage."""

import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from andaaz.config import Settings
from andaaz.errors import InputError
from andaaz.pipeline import _ResolvedProviders, build_recipe, describe_frames
from andaaz.providers.agent_local import LocalAgentProvider, extract_ingredients
from andaaz.providers.stt_local import LocalWhisperSTTProvider
from andaaz.providers.vision_local import LocalVisionProvider
from andaaz.render import render_recipe_html
from andaaz.review import review_recipe
from andaaz.schemas import Recipe, Segment, VisualEvent
from scripts.eval_pipeline import evaluate_recipe


def _providers(cfg):
    return _ResolvedProviders(
        Mock(),
        Mock(),
        LocalVisionProvider(cfg),
        LocalAgentProvider(),
        {"agent": "local", "vision": "local"},
    )


def _speech():
    return [
        Segment(start=0, end=4, text="Gajar ka halwa."),
        Segment(start=4, end=8, text="Thoda sa ghee daalo."),
    ]


def test_ollama_resize_dedupe_and_grounded_range(monkeypatch, tmp_path):
    path = tmp_path / "frame.jpg"
    Image.new("RGB", (960, 480), "blue").save(path)
    calls = []

    def request(route, body=None):
        calls.append(route)
        if route == "/api/tags":
            return {"models": [{"name": "moondream:latest"}]}
        with Image.open(io.BytesIO(base64.b64decode(body["images"][0]))) as image:
            assert image.size == (512, 256)
        return {
            "response": json.dumps(
                {
                    "description": "Adding ghee",
                    "cues": ["melted ghee"],
                    "actions": ["pouring"],
                    "utensils_visible": ["steel spoon"],
                    "portion_cue": "spoon half full",
                }
            )
        }

    monkeypatch.setattr("andaaz.providers.vision_local._request", request)
    cfg = Settings(local_vision_mode="ollama", local_vision_model="moondream")
    providers = _providers(cfg)
    result = describe_frames([(5, path), (6, path)], cfg, providers, "test")
    assert calls == ["/api/tags", "/api/generate"]
    recipe = build_recipe(_speech(), result, cfg, providers, "test")
    assert recipe.providers["vision"] == "local (ollama: moondream)"
    assert "no visual analysis" not in render_recipe_html(recipe)
    assert recipe.ingredients[-1].qty == "Thoda sa"
    assert recipe.steps[0].cues == ["melted ghee"]
    u = recipe.steps[0].uncertainties[0]
    assert u.confidence == "medium" and "5.0s" in u.evidence and "–" in u.interpretation
    metrics = evaluate_recipe(recipe, {"utensil_cues": [{"timestamp": 5, "utensil": "spoon"}]})
    assert metrics.utensil_cue_recall == 1 and metrics.bounded_range_violations == 0


@pytest.mark.parametrize(
    "responses",
    [
        [ConnectionRefusedError()],
        [{"models": []}],
        [{"models": [{"name": "moondream"}]}, {"response": "invalid"}],
    ],
)
def test_ollama_unavailable(monkeypatch, tmp_path, responses):
    path = tmp_path / "frame.jpg"
    Image.new("RGB", (10, 10)).save(path)
    monkeypatch.setattr("andaaz.providers.vision_local._request", Mock(side_effect=responses))
    cfg = Settings(local_vision_mode="ollama", local_vision_model="moondream")
    providers = _providers(cfg)
    result = describe_frames([(5, path)], cfg, providers, "test")
    assert result.events[0].confidence == 0
    recipe = build_recipe(_speech(), result, cfg, providers, "test")
    assert recipe.providers["vision"] == "local (stub)"
    assert recipe.providers["fallback_used"] == "true"
    assert "no visual analysis" in render_recipe_html(recipe)
    assert not recipe.steps[0].uncertainties[0].evidence


def test_no_unrelated_frame_and_prior_requires_opt_in():
    speech = _speech()
    event = VisualEvent(
        timestamp=1,
        description="pour",
        actions=["add"],
        utensils=["cup"],
        portion_cue="cup half full",
    )
    recipe = LocalAgentProvider().synthesize_recipe(speech, [event], "test", {})
    review_recipe(recipe, speech, [event], False)
    u = recipe.steps[0].uncertainties[0]
    assert not u.interpretation
    review_recipe(recipe, speech, [event], True)
    assert "no visual confirmation" in u.interpretation and u.confidence == "low"


def test_review_bad_timing_and_unmatched_quantity():
    speech = [
        Segment(start=1, end=2, text="Ab isme sab kuch daal do aur thoda ghee daal do."),
        Segment(start=15, end=20, text="एक किलो"),
    ]
    recipe = LocalAgentProvider().synthesize_recipe(speech, [], "test", {})
    review_recipe(recipe, speech, [], False)
    assert recipe.steps[0].start is None
    assert "Review needed" in recipe.notes[0] and "एक किलो" in recipe.notes[0]
    with pytest.raises(InputError):
        review_recipe(Recipe(name="empty"), [], [], False)


def test_later_quantity_and_no_bleed():
    items = extract_ingredients(
        [
            Segment(start=0, end=2, text="गाजर का हलवा"),
            Segment(start=3, end=5, text="एक किलो गाजर"),
            Segment(start=6, end=8, text="चीनी डालो"),
        ]
    )
    assert [i.qty for i in items] == ["एक किलो", "not stated"]


def test_mps_failure_during_decode_retries_on_cpu(monkeypatch, tmp_path):
    provider = LocalWhisperSTTProvider(Settings(whisper_device="mps"))

    def failed():
        raise RuntimeError("MPS unavailable")
        yield

    gpu = Mock()
    gpu.transcribe.return_value = (failed(), None)
    cpu = Mock()
    cpu.transcribe.return_value = ([SimpleNamespace(start=0, end=2, text="घी डालो")], None)
    get_model = Mock(side_effect=[gpu, cpu])
    monkeypatch.setattr(provider, "_get_model", get_model)
    assert provider.transcribe(tmp_path / "audio.wav", "test")[0].text == "घी डालो"
    assert [c.args[1] for c in get_model.call_args_list] == ["mps", "cpu"]


def test_ambiguous_transcript_does_not_assign_milk_to_carrots():
    speech = [
        Segment(start=0, end=2, text="गाजर लेकर"),
        Segment(start=2, end=4, text="और डालेंगे 2 गलास दूद"),
    ]
    items = extract_ingredients(speech)
    assert items[0].qty == "not stated"
    assert items[1].item.startswith("Possible ") and items[1].qty == "2 गलास"
    assert "दूद" in items[1].note and items[1].uncertainties[0].confidence == "low"


def test_explicit_approximate_metric_is_preserved():
    item = extract_ingredients([Segment(start=0, end=3, text="लगभग 200 ग्राम चीनी डालो")])[0]
    assert item.qty == "लगभग 200 ग्राम"
    assert item.uncertainties[0].interpretation is None


def test_mixed_script_and_repetition_marked_for_review():
    speech = [Segment(start=1, end=5, text="घी डालो फिर फिर फिर फिर")]
    recipe = LocalAgentProvider().synthesize_recipe(speech, [], "test", {})
    review_recipe(recipe, speech, [], False)
    assert "repeated words" in recipe.notes[0]
    assert "Verify" in recipe.steps[0].instruction
    assert render_recipe_html(recipe).count("Review needed") == 1
