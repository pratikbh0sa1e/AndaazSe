"""Tests for Pydantic v2 schemas and vague-term validation."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from andaaz.schemas import Ingredient, Recipe, RecipeStep, Segment, Uncertainty, VisualEvent


def test_recipe_round_trip_valid() -> None:
    recipe = Recipe(
        name="Dadi's Gajar Ka Halwa",
        servings="4",
        ingredients=[
            Ingredient(item="Carrots", qty="1 kg"),
            Ingredient(
                item="Ghee",
                qty="thoda sa",
                uncertainties=[
                    Uncertainty(
                        term="thoda",
                        interpretation="about 2 tablespoons, per frame at 00:16",
                        evidence="frame_002.jpg at 00:16",
                        confidence="medium",
                    )
                ],
            ),
        ],
        tools=["kadhai", "wooden spatula"],
        steps=[
            RecipeStep(
                step_number=1,
                instruction="Heat ghee in the kadhai.",
                spoken="Kadhai mein thoda sa ghee daal do.",
                start=12.0,
                end=18.0,
                cues=["ghee melts and shimmers"],
                uncertainties=[Uncertainty(term="thoda", confidence="low")],
            )
        ],
        notes=["Keep stirring so milk does not stick."],
        generated_at=datetime.now(UTC),
        providers={"stt": "aws", "vision": "aws", "llm": "bedrock", "storage": "s3"},
        job_id="job123",
    )
    dumped = recipe.model_dump_json()
    restored = Recipe.model_validate_json(dumped)
    assert restored.name == recipe.name
    assert restored.steps[0].uncertainties[0].term == "thoda"


def test_recipe_validator_rejects_missing_uncertainty() -> None:
    with pytest.raises(ValidationError, match="missing Uncertainty"):
        Recipe(
            name="Gajar Ka Halwa",
            ingredients=[Ingredient(item="Sugar", qty="andaza se")],
            steps=[],
            providers={"stt": "local"},
            job_id="job123",
        )


def test_uncertainty_rejects_invented_grams_without_evidence() -> None:
    with pytest.raises(ValidationError, match="without visual evidence"):
        Uncertainty(term="thoda", interpretation="50g", evidence=None, confidence="low")


def test_uncertainty_rejects_high_confidence_with_metric_interpretation() -> None:
    with pytest.raises(ValidationError, match="confidence <= medium"):
        Uncertainty(
            term="thoda",
            interpretation="50g",
            evidence="frame at 00:24",
            confidence="high",
        )


def test_segment_and_visual_event() -> None:
    seg = Segment(start=0.0, end=4.5, text="Gajar ko kaddukas kar lo")
    ev = VisualEvent(timestamp=4.0, description="Grating carrots", ingredients_seen=["carrots"])
    assert seg.end > seg.start
    assert ev.ingredients_seen == ["carrots"]
