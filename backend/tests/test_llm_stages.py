"""Tests for Part 10D 3-stage LLM extraction contracts, validators, and retry-once flow."""

from __future__ import annotations

import pytest

from andaaz.agent_stages import (
    ExtractionPlan,
    NormalizationPlan,
    NormalizedSentence,
    SegmentationPlan,
    StepRange,
    assemble_recipe_from_stages,
    run_with_single_retry,
    validate_and_ground_extraction,
    validate_normalization,
    validate_segmentation,
)
from andaaz.errors import ProviderError
from andaaz.schemas import Ingredient, Segment, VisualEvent


def test_stage1_rejects_dropped_vague_term_and_invented_number() -> None:
    bad = NormalizationPlan(
        sentences=[
            NormalizedSentence(
                index=0,
                spoken="Thoda sa ghee daal do.",
                normalized="Add 50g ghee.",
            )
        ]
    )
    violations = validate_normalization(bad)
    assert any("dropped vague terms" in v for v in violations)
    assert any("ungrounded numbers" in v for v in violations)

    good = NormalizationPlan(
        sentences=[
            NormalizedSentence(
                index=0,
                spoken="Thoda sa ghee daal do.",
                normalized="Thoda sa ghee daalo (50g).",
            )
        ]
    )
    assert validate_normalization(good, alt_hypotheses=["50g ghee"]) == []


def test_stage2_rejects_overlap_and_out_of_bounds() -> None:
    bad = SegmentationPlan(
        ranges=[
            StepRange(start_idx=0, end_idx=2, kind="action", instruction="A"),
            StepRange(start_idx=1, end_idx=5, kind="action", instruction="B"),
        ]
    )
    violations = validate_segmentation(bad, num_sentences=3)
    assert any("out of bounds" in v for v in violations)
    assert any("overlaps" in v for v in violations)


def test_stage2_rejects_missing_middle_sentence_indices() -> None:
    incomplete = SegmentationPlan(
        ranges=[
            StepRange(start_idx=0, end_idx=0, kind="intro", instruction="Intro"),
            StepRange(start_idx=3, end_idx=3, kind="action", instruction="Final"),
        ]
    )
    violations = validate_segmentation(incomplete, num_sentences=4)
    assert any("Missing sentence indices" in v and "[1, 2]" in v for v in violations)


def test_assemble_recipe_keeps_ingredient_mention_cooking_steps() -> None:
    sentences = [
        Segment(start=0.0, end=3.0, text="Aaj masala bati banayenge."),
        Segment(start=3.0, end=8.0, text="Kadhai mein sarso ka tel aur jeera daalo."),
        Segment(start=8.0, end=13.0, text="Lal mirch powder, haldi powder, namak."),
        Segment(start=13.0, end=18.0, text="Serve hot with ghee."),
    ]
    norm_plan = NormalizationPlan(
        sentences=[
            NormalizedSentence(index=i, spoken=s.text, normalized=s.text)
            for i, s in enumerate(sentences)
        ]
    )
    seg_plan = SegmentationPlan(
        ranges=[
            StepRange(start_idx=0, end_idx=0, kind="intro", instruction="Intro"),
            StepRange(
                start_idx=1,
                end_idx=1,
                kind="action",
                instruction="Heat mustard oil and add cumin seeds.",
            ),
            StepRange(
                start_idx=2,
                end_idx=2,
                kind="ingredient_mention",
                instruction="Add red chili powder, turmeric, and salt.",
            ),
            StepRange(start_idx=3, end_idx=3, kind="aside", instruction="Serve hot."),
        ]
    )
    recipe = assemble_recipe_from_stages(
        sentences=sentences,
        norm_plan=norm_plan,
        seg_plan=seg_plan,
        ext_plan=ExtractionPlan(name="Masala Bati"),
        events=[],
        job_id="bati01",
        providers={"stt": "local", "vision": "gemini", "llm": "groq", "agent": "strands"},
    )
    assert len(recipe.steps) == 2
    assert recipe.steps[0].instruction == "Heat mustard oil and add cumin seeds."
    assert recipe.steps[1].instruction == "Add red chili powder, turmeric, and salt."


def test_stage3_drops_hallucinated_ingredients_not_in_transcript() -> None:
    plan = ExtractionPlan(
        name="Classic Beef Stew",
        notes=["Make sure to brown the beef on all sides.", "Serve hot."],
        ingredients=[
            Ingredient(item="beef", qty="1 lb", source_span="1 lb beef"),
            Ingredient(item="bacon", qty="4 slices", source_span="4 slices bacon"),
            Ingredient(
                item="besan",
                qty="thoda sa",
                quantity_kind="vague",
                quantity_text="thoda sa",
                source_span="thoda sa besan",
            ),
        ],
    )
    cleaned, violations = validate_and_ground_extraction(plan, "Kadhai mein thoda sa besan bhuno.")
    assert cleaned.name == "Dadi's Hinglish Recipe"
    assert cleaned.notes == ["Serve hot."]
    assert [ing.item for ing in cleaned.ingredients] == ["besan"]
    assert any("beef" in v and "bacon" in v for v in violations)
    assert any("Hallucinated dish name" in v for v in violations)


def test_retry_once_recovers_or_raises_provider_error() -> None:
    calls: list[str | None] = []

    def flaky_stage(err: str | None) -> SegmentationPlan:
        calls.append(err)
        if err is None:
            return SegmentationPlan(
                ranges=[
                    StepRange(start_idx=1, end_idx=1, kind="action", instruction="Bad"),
                    StepRange(start_idx=0, end_idx=0, kind="action", instruction="Order"),
                ]
            )
        return SegmentationPlan(
            ranges=[StepRange(start_idx=0, end_idx=1, kind="action", instruction="Good")]
        )

    plan, remaining = run_with_single_retry(
        "segmentation",
        invoke=flaky_stage,
        validate=lambda p: validate_segmentation(p, num_sentences=2),
    )
    assert len(calls) == 2 and calls[1] is not None
    assert remaining == []
    assert plan.ranges[0].instruction == "Good"

    with pytest.raises(ProviderError, match="StageValidationFailed"):
        run_with_single_retry(
            "segmentation",
            invoke=lambda _e: SegmentationPlan(
                ranges=[StepRange(start_idx=0, end_idx=9, kind="action", instruction="Bad")]
            ),
            validate=lambda p: validate_segmentation(p, num_sentences=2),
        )


def test_assemble_recipe_computes_word_timings_and_grounds_quantities() -> None:
    sentences = [
        Segment(start=0.0, end=2.5, text="Namaste dosto!"),
        Segment(start=3.0, end=6.0, text="Kadhai mein thoda sa ghee daalo."),
        Segment(start=6.5, end=9.5, text="Do glass doodh daal ke paka lo."),
    ]
    norm_plan = NormalizationPlan(
        sentences=[
            NormalizedSentence(index=i, spoken=s.text, normalized=s.text)
            for i, s in enumerate(sentences)
        ]
    )
    seg_plan = SegmentationPlan(
        ranges=[
            StepRange(start_idx=0, end_idx=0, kind="intro", instruction="Intro"),
            StepRange(start_idx=1, end_idx=1, kind="action", instruction="Heat ghee."),
            StepRange(start_idx=2, end_idx=2, kind="action", instruction="Simmer milk."),
        ]
    )
    ext_plan = ExtractionPlan(
        name="Dadi's Halwa",
        ingredients=[
            Ingredient(
                item="Doodh",
                qty="Do glass",
                quantity_kind="exact",
                quantity_text="Do glass",
            ),
            Ingredient(
                item="Sugar",
                qty="200g",
                quantity_kind="exact",
                quantity_text="200g",
            ),
        ],
    )
    grounded, violations = validate_and_ground_extraction(
        ext_plan,
        " ".join(s.text for s in sentences),
    )
    assert len(violations) == 1
    assert grounded.ingredients[1].quantity_kind == "unspecified"

    recipe = assemble_recipe_from_stages(
        sentences=sentences,
        norm_plan=norm_plan,
        seg_plan=seg_plan,
        ext_plan=grounded,
        events=[VisualEvent(timestamp=4.0, description="Ghee melting in kadhai")],
        job_id="stage01",
        providers={"stt": "local", "vision": "aws", "agent": "strands"},
    )
    assert recipe.intro == ["Namaste dosto!"]
    assert len(recipe.steps) == 2
    assert (recipe.steps[0].start, recipe.steps[0].end) == (3.0, 6.0)
    assert (recipe.steps[1].start, recipe.steps[1].end) == (6.5, 9.5)
    assert recipe.steps[0].uncertainties[0].evidence == "Ghee melting in kadhai"
