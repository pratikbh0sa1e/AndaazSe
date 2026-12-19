"""Tests for Part 10C Hinglish/Devanagari quantity parsing and grounding."""

from __future__ import annotations

import logging

from andaaz.providers.agent_local import LocalAgentProvider
from andaaz.schemas import Ingredient, Segment
from andaaz.utils.quantities import parse_explicit_quantities, verify_quantity_grounding


def test_parse_sample60_explicit_quantities_without_conversion() -> None:
    q1 = parse_explicit_quantities("ek kilo laal laal gajar lekar")
    assert len(q1) == 1
    assert q1[0].text == "ek kilo"
    assert q1[0].kind == "exact"

    q2 = parse_explicit_quantities("usme do glass doodh daalo")
    assert len(q2) == 1
    assert q2[0].text == "do glass"
    assert q2[0].kind == "exact"

    q3 = parse_explicit_quantities("yeh lagbhag paanch sau ml hai")
    assert len(q3) == 1
    assert q3[0].text == "lagbhag paanch sau ml"
    assert q3[0].kind == "approximate"

    q4 = parse_explicit_quantities("एक किलो गाजर और २ कप दूध")
    assert [q.text for q in q4] == ["एक किलो", "२ कप"]


def test_unspecified_when_no_quantity_stated() -> None:
    recipe = LocalAgentProvider().synthesize_recipe(
        segments=[Segment(start=0.0, end=3.0, text="Ab kadhai mein ghee daal do.")],
        events=[],
        job_id="q01",
        providers={"stt": "local", "vision": "local", "agent": "local"},
    )
    ghee = next(i for i in recipe.ingredients if i.item == "Ghee")
    assert ghee.qty == "not stated"
    assert ghee.quantity_kind == "unspecified"
    assert ghee.quantity_text is None


def test_grounding_drops_ungrounded_quantity_and_warns(caplog) -> None:
    ing = Ingredient(
        item="Doodh (milk)",
        qty="500 ml",
        quantity_kind="exact",
        quantity_text="500 ml",
        source_span="s0:0.0-3.0s",
    )
    with caplog.at_level(logging.WARNING, logger="andaaz.utils.quantities"):
        checked = verify_quantity_grounding(ing, "Ab isme doodh daal do.")
    assert checked.quantity_kind == "unspecified"
    assert checked.qty == "not stated"
    assert checked.quantity_text is None
    assert any(r.message == "quantity_ungrounded_dropped" for r in caplog.records)


def test_fuzzy_unit_matching_accepts_near_misses_only() -> None:
    q_kil = parse_explicit_quantities("एक किल गाजर")
    assert len(q_kil) == 1
    assert q_kil[0].text == "एक किल"
    assert q_kil[0].kind == "exact"

    q_gilas = parse_explicit_quantities("do gilas doodh")
    assert len(q_gilas) == 1
    assert q_gilas[0].text == "do gilas"
    assert q_gilas[0].kind == "exact"

    # Non-unit words must NOT match as quantities.
    assert parse_explicit_quantities("do bade gajar") == []
