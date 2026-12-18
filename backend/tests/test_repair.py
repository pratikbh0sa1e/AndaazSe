"""Tests for auto-repairing missing Uncertainty coverage."""

import logging

from andaaz.schemas import DraftRecipe, Ingredient, RecipeStep, repair_uncertainties


def test_repair_uncertainties_adds_missing_and_logs(caplog) -> None:
    draft = DraftRecipe(
        name="Gajar Ka Halwa",
        ingredients=[
            Ingredient(item="Ghee", qty="thoda sa"),
            Ingredient(item="Cardamom", qty="chutki bhar"),
        ],
        steps=[
            RecipeStep(
                step_number=1,
                instruction="Add sugar to taste.",
                spoken="Swad anusar cheeni daal ke pakao.",
            )
        ],
        providers={"stt": "local"},
        job_id="repair123",
    )

    with caplog.at_level(logging.WARNING, logger="andaaz.schemas"):
        repaired = repair_uncertainties(draft)

    assert len(repaired.ingredients[0].uncertainties) == 1
    assert repaired.ingredients[0].uncertainties[0].term == "thoda"
    assert repaired.ingredients[0].uncertainties[0].confidence == "low"
    assert repaired.ingredients[1].uncertainties[0].term == "chutki"
    assert repaired.steps[0].uncertainties[0].term == "swad anusar"

    warn_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert warn_msgs.count("uncertainty_autorepaired") == 3
