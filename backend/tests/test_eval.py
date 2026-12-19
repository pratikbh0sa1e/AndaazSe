"""Tests for Part 10E evaluation harness."""

from __future__ import annotations

from andaaz.schemas import Ingredient, Recipe, RecipeStep, Uncertainty
from scripts.eval_pipeline import evaluate_recipe


def test_evaluate_recipe_computes_precision_recall_and_zero_defects() -> None:
    recipe = Recipe(
        name="Halwa",
        ingredients=[
            Ingredient(item="Gajar (carrots)", qty="ek kilo", quantity_kind="exact"),
            Ingredient(
                item="Ghee",
                qty="thoda",
                quantity_kind="vague",
                uncertainties=[Uncertainty(term="thoda", confidence="low")],
            ),
        ],
        steps=[
            RecipeStep(
                step_number=1,
                instruction="Wash carrots.",
                spoken="Ek kilo gajar le lo.",
                start=1.0,
                end=4.0,
            ),
            RecipeStep(
                step_number=2,
                instruction="Add ghee.",
                spoken="Thoda ghee daalo.",
                start=4.5,
                end=8.0,
                uncertainties=[Uncertainty(term="thoda", confidence="low")],
            ),
        ],
        job_id="eval01",
    )
    gold = {
        "steps": [
            {"start": 1.0, "end": 4.0, "action": "wash"},
            {"start": 4.5, "end": 8.0, "action": "ghee"},
        ],
        "ingredients": [
            {"item": "gajar", "qty": "ek kilo", "kind": "exact"},
            {"item": "ghee", "qty": "thoda", "kind": "vague"},
        ],
        "vague_terms": ["thoda"],
    }
    metrics = evaluate_recipe(recipe, gold)
    assert metrics.ingredient_precision == 1.0
    assert metrics.ingredient_recall == 1.0
    assert metrics.ingredient_f1 == 1.0
    assert metrics.quantity_exact_match == 1.0
    assert metrics.vague_term_recall == 1.0
    assert metrics.mean_step_boundary_error_s == 0.0
    assert metrics.duplicate_timestamps == 0
    assert metrics.invented_numbers == 0
