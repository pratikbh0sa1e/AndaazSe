"""Pydantic v2 data contracts and vague-quantity uncertainty guards."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from andaaz.logging_conf import get_logger
from andaaz.utils.vague import find_vague_terms

logger = get_logger("schemas")

_EXACT_METRIC_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:g|gm|gms|gram|grams|kg|ml|l|litre|litres|liter|liters)\b",
    flags=re.IGNORECASE,
)


class Segment(BaseModel):
    """A timestamped speech segment from transcription."""

    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    text: str
    speaker: str | None = None


class VisualEvent(BaseModel):
    """A timestamped visual observation extracted from a video frame."""

    timestamp: float = Field(ge=0.0)
    description: str
    frame_path: str | None = None
    ingredients_seen: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    cues: list[str] = Field(default_factory=list)


class Uncertainty(BaseModel):
    """Flagged uncertainty for a vague culinary term."""

    term: str
    interpretation: str | None = None
    evidence: str | None = None
    confidence: Literal["low", "medium", "high"] = "low"

    @model_validator(mode="after")
    def _guard_invented_metrics(self) -> Uncertainty:
        """Reject invented gram/ml quantities or high confidence without visual evidence."""
        if self.interpretation and _EXACT_METRIC_RE.search(self.interpretation):
            if not self.evidence:
                raise ValueError(
                    f"Uncertainty for '{self.term}' cannot specify gram/ml '{self.interpretation}' "
                    "without visual evidence."
                )
            if self.confidence == "high":
                raise ValueError(
                    f"Uncertainty for '{self.term}' with vague-term interpretation must keep "
                    "confidence <= medium."
                )
        return self


class Ingredient(BaseModel):
    """A recipe ingredient preserving Dadi's original quantity wording."""

    item: str
    qty: str
    note: str | None = None
    uncertainties: list[Uncertainty] = Field(default_factory=list)


class RecipeStep(BaseModel):
    """A single cooking step aligned with speech and visual cues."""

    step_number: int = Field(ge=1)
    instruction: str
    spoken: str = ""
    start: float | None = Field(default=None, ge=0.0)
    end: float | None = Field(default=None, ge=0.0)
    cues: list[str] = Field(default_factory=list)
    uncertainties: list[Uncertainty] = Field(default_factory=list)


class DraftRecipe(BaseModel):
    """Unvalidated recipe schema used as LLM structured output before auto-repair."""

    name: str
    servings: str | None = None
    ingredients: list[Ingredient] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    steps: list[RecipeStep] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    providers: dict[str, str] = Field(default_factory=dict)
    job_id: str = ""


class Recipe(DraftRecipe):
    """Validated recipe contract enforcing uncertainty coverage for all vague terms."""

    @model_validator(mode="after")
    def _validate_vague_coverage(self) -> Recipe:
        for idx, ing in enumerate(self.ingredients):
            vague_terms = find_vague_terms(ing.qty)
            if not vague_terms:
                continue
            covered = {
                t.lower() for u in ing.uncertainties for t in find_vague_terms(u.term) or [u.term]
            }
            missing = [term for term in vague_terms if term.lower() not in covered]
            if missing:
                raise ValueError(
                    f"Ingredient {idx} ('{ing.item}', qty='{ing.qty}') is missing Uncertainty "
                    f"coverage for vague terms: {missing}"
                )

        for step in self.steps:
            vague_terms = find_vague_terms(step.spoken)
            if not vague_terms:
                continue
            covered = {
                t.lower() for u in step.uncertainties for t in find_vague_terms(u.term) or [u.term]
            }
            missing = [term for term in vague_terms if term.lower() not in covered]
            if missing:
                raise ValueError(
                    f"Step {step.step_number} (spoken='{step.spoken}') is missing Uncertainty "
                    f"coverage for vague terms: {missing}"
                )

        return self


def repair_uncertainties(draft: DraftRecipe) -> Recipe:
    """Ensure every vague term in ingredients/steps has an Uncertainty, then validate."""
    repaired_count = 0

    for ing in draft.ingredients:
        vague_terms = find_vague_terms(ing.qty)
        covered = {
            t.lower() for u in ing.uncertainties for t in find_vague_terms(u.term) or [u.term]
        }
        for term in vague_terms:
            if term.lower() not in covered:
                ing.uncertainties.append(
                    Uncertainty(
                        term=term,
                        interpretation=None,
                        evidence=None,
                        confidence="low",
                    )
                )
                covered.add(term.lower())
                repaired_count += 1
                logger.warning(
                    "uncertainty_autorepaired",
                    extra={"extra_data": {"target": "ingredient", "item": ing.item, "term": term}},
                )

    for step in draft.steps:
        vague_terms = find_vague_terms(step.spoken)
        covered = {
            t.lower() for u in step.uncertainties for t in find_vague_terms(u.term) or [u.term]
        }
        for term in vague_terms:
            if term.lower() not in covered:
                step.uncertainties.append(
                    Uncertainty(
                        term=term,
                        interpretation=None,
                        evidence=None,
                        confidence="low",
                    )
                )
                covered.add(term.lower())
                repaired_count += 1
                logger.warning(
                    "uncertainty_autorepaired",
                    extra={
                        "extra_data": {
                            "target": "step",
                            "step_number": step.step_number,
                            "term": term,
                        }
                    },
                )

    if repaired_count:
        logger.info(
            "uncertainty_autorepair_summary",
            extra={"extra_data": {"repaired_count": repaired_count}},
        )

    return Recipe.model_validate(draft.model_dump())
