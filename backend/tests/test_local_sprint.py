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
    mock = Mock(side_effect=[{"response": '{"step_1":"Add some ghee."}'}, TimeoutError()])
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


@pytest.mark.parametrize("language", ["English", "Hindi", "Hinglish"])
def test_direct_commands_translate_without_model(language, monkeypatch):
    rows = json.loads((BACKEND_ROOT / "eval/gold/rewrites.json").read_text())
    rows = [row for row in rows if row.get("direct")]
    assert len(rows) >= 12
    provider = get_agent_provider(
        Settings(
            agent_provider="local",
            llm_provider="local",
            local_agent_mode="ollama",
            recipe_language=language,
        )
    )
    request = Mock(side_effect=AssertionError("No inference needed"))
    monkeypatch.setattr("andaaz.providers.agent_ollama.request", request)
    speech = [Segment(start=i * 4, end=i * 4 + 3, text=row["speech"]) for i, row in enumerate(rows)]
    result = provider.synthesize_recipe(speech, [], "j1", {})
    assert [step.spoken for step in result.steps] == [s.text for s in speech]
    assert [step.instruction for step in result.steps] == [row[language] for row in rows]
    assert result.providers["agent"] == "local" and result.providers["language"] == language
    request.assert_not_called()


@pytest.mark.parametrize(
    "speech",
    [
        "नमक मत डालें।",
        "घी में भून लें।",
        "3 minutes boil milk.",
        "थोड़ा घी डालें।",
        "Add salt and water.",
        "Peel and chop the onions.",
        "Chop carrots finely.",
        "1 kg carrots 2 cups milk",
        "भूनें जब तक सुनहरा हो जाए।",
    ],
)
def test_direct_commands_leave_complex_or_uncertain_speech_alone(speech):
    from andaaz.providers.commands import translate_command

    assert translate_command(speech, "English") is None


@pytest.mark.parametrize(
    ("speech", "candidate"),
    [
        ("थोड़ा सा घी डालें", "Add ghee."),
        ("थोड़ा सा नमक डालें", "Add the salt."),
        ("दूध 10 मिनट उबाल लें", "Boil 10 milk."),
        ("डाल कर मिला लें", "Mix it and add it."),
        ("1 cup milk and 2 cups water डालें", "Add 1 cup water and 2 cups milk."),
        ("Add water", "Add water and 水."),
    ],
)
def test_rejects_dropped_qualifiers_or_reordered_evidence(speech, candidate):
    assert not _supported(speech, candidate, "English")


def test_rewrites_use_step_keys_and_reject_missing_or_extra_edits(monkeypatch):
    from andaaz.providers.agent_ollama import rewrite

    request = Mock(
        side_effect=[
            {"response": '{"step_2":"Grind it.","step_1":"Roast it."}'},
            {"response": '{"step_1":"Roast it."}'},
            {"response": '{"step_1":"Roast it.","step_3":"Mix it."}'},
        ]
    )
    monkeypatch.setattr("andaaz.providers.agent_ollama.request", request)
    rows = ["भून लें", "पीस लें"]
    assert rewrite(rows, "model", "English") == ["Roast it.", "Grind it."]
    assert request.call_args.args[1]["format"]["required"] == ["step_1", "step_2"]
    for _ in range(2):
        with pytest.raises(ValueError, match="Misaligned"):
            rewrite(rows, "model", "English")


def test_take_before_clean_is_separate_from_auxiliary_verb():
    assert _supported("एक किलो गाजर लेकर साफ करें।", "एक किलो गाजर लें और साफ करें।", "Hindi")
    assert not _supported("स्कूप से एक चम्मच दूध डालें", "Add milk.", "English")
    assert not _supported("दस केसर के धागे डालें", "Add saffron.", "English")


@pytest.mark.parametrize(
    ("language", "cue"),
    [("English", "Add then mix"), ("Hindi", "डालें फिर मिलाएँ"), ("Hinglish", "Daalo phir milao")],
)
def test_rejected_edit_can_only_add_a_cue_alongside_speech(language, cue, monkeypatch):
    provider = get_agent_provider(
        Settings(
            agent_provider="local",
            llm_provider="local",
            local_agent_mode="ollama",
            recipe_language=language,
        )
    )
    speech = "इसे डाल कर अच्छी तरह मिला लें।"
    monkeypatch.setattr("andaaz.providers.agent_ollama.rewrite", lambda *args: ["Add garlic"])
    recipe = provider.synthesize_recipe([Segment(start=3, end=7, text=speech)], [], "job", {})
    step = recipe.steps[0]
    assert step.instruction == f"{cue} — {speech}"
    assert step.spoken == speech and (step.start, step.end) == (3, 7)
    assert recipe.providers["fallback_used"] == "true"
    assert recipe.providers["agent"] == "local"
    assert recipe.providers["language"] == language


@pytest.mark.parametrize(
    "source", ["कभी मत डालें", "पहले 10 मिनट पकाएँ", "दूध डालें", "जब तक पके तब तक पकाएँ"]
)
def test_no_partial_action_cue_for_sensitive_or_named_steps(source):
    from andaaz.providers.agent_ollama import _action_cue

    assert _action_cue(source, "Hinglish") is None
