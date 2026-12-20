"""Offline cooking fixtures, grounded rewrites and visual cross-checks."""

import json
from unittest.mock import Mock

import pytest

from andaaz.config import BACKEND_ROOT, Settings
from andaaz.providers.agent_local import corroborate_ingredients, extract_ingredients
from andaaz.providers.agent_ollama import _supported
from andaaz.providers.factory import get_agent_provider
from andaaz.schemas import Ingredient, Recipe, Segment, VisualEvent


@pytest.mark.parametrize("case", json.loads((BACKEND_ROOT / "eval/gold/cooking.json").read_text()))
def test_cooking_gold(case):
    (item,) = extract_ingredients([Segment(start=0, end=4, text=case["speech"])])
    assert (item.item, item.qty, item.quantity_kind) == (
        case["ingredient"],
        case["qty"],
        case["kind"],
    )


def test_rewrite_rejects_substitution():
    assert not _supported("गाजर को छील लें।", "Grate the carrots.")
    assert not _supported("गाजर को छील लें।", "Peel the bell pepper.")
    assert not _supported("Add ghee", "Add 250 grams ghee")
    assert not _supported("भून लिया है", "Roast two big camphor seeds.")
    assert not _supported("डालते हुए भूनेंगे", "Add the cashews and roast them.")
    assert _supported("अच्छे से मिला लें", "Mix it well.")
    assert _supported("गाजर को छील लें।", "Peel the carrots.")


def test_ollama_preserves_evidence_on_failure(monkeypatch):
    provider = get_agent_provider(
        Settings(
            agent_provider="local",
            llm_provider="local",
            local_agent_mode="ollama",
            recipe_language="English",
        )
    )
    mock = Mock(side_effect=[{"response": '{"instructions":["Add some ghee."]}'}, TimeoutError()])
    monkeypatch.setattr("andaaz.providers.agent_ollama.request", mock)
    speech = [Segment(start=3, end=5, text="Thoda sa ghee daalo.")]
    r = provider.synthesize_recipe(speech, [], "j1", {})
    assert r.steps[0].instruction == "Add some ghee." and r.steps[0].spoken == speech[0].text
    assert r.ingredients[0].qty == "Thoda sa"
    fallback = provider.synthesize_recipe(speech, [], "j2", {})
    assert fallback.providers["fallback_used"] == "true"
    assert fallback.steps[0].instruction == speech[0].text


def test_two_frame_suggestion_never_assigns_amounts():
    r = Recipe(
        name="Test",
        ingredients=[Ingredient(item="Ghee", qty="thoda sa", uncertainties=[{"term": "thoda"}])],
    )
    events = [
        VisualEvent(timestamp=t, description="pour", ingredients_seen=["milk", "ghee"])
        for t in [0, 5]
    ]
    events.append(VisualEvent(timestamp=8, description="", ingredients_seen=["salt"]))
    corroborate_ingredients(r, events)
    assert len(r.ingredients) == 2
    assert r.ingredients[0].qty == "thoda sa" and "0.0s" in r.ingredients[0].note
    assert r.ingredients[1].item.startswith("Possible ") and r.ingredients[1].qty == "not stated"


@pytest.mark.parametrize("row", json.loads((BACKEND_ROOT / "eval/gold/rewrites.json").read_text()))
def test_language_specific_rewrites(row):
    for language in ("English", "Hindi", "Hinglish"):
        for target in ("English", "Hindi", "Hinglish"):
            assert _supported(row["speech"], row[target], language) == (target == language)


@pytest.mark.parametrize(
    ("speech", "candidate"),
    [
        ("डालें", "Add 2 cloves of garlic."),
        ("घी मत डालें", "Add ghee."),
        ("Do not add milk", "Add milk."),
        ("इसे पीस लें", "Grind it in the mixer."),
        ("अच्छे से मिला लें", "Mix it in syrup."),
        ("दूध डालें", "Add two cups of milk."),
        ("एक किलो गाजर लेकर", "Take एक किलो carrots and add oil."),
        ("गाजर को छील लें", "Peel carrots with parsley."),
        ("जब तक दूध सूख न जाए पकाएं", "Cook milk."),
    ],
)
def test_unsupported_edits(speech, candidate):
    assert not _supported(speech, candidate, "English")
