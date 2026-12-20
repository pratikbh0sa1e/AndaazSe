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


SentenceKind = Literal["intro", "action", "ingredient_mention", "aside"]
QuantityKind = Literal["exact", "approximate", "vague", "unspecified"]


class Word(BaseModel):
    """A single word-level timestamp from STT."""

    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    text: str
    confidence: float | None = None


class Segment(BaseModel):
    """A timestamped speech segment from transcription."""

    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    text: str
    speaker: str | None = None
    words: list[Word] = Field(default_factory=list)
    kind: SentenceKind | None = None


class VisualEvent(BaseModel):
    """A timestamped visual observation extracted from a video frame."""

    timestamp: float = Field(ge=0.0)
    description: str
    utensils: list[str] = Field(default_factory=list)
    portion_cue: str | None = None
    confidence: float = Field(default=0.6, ge=0, le=1)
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
    quantity_kind: QuantityKind = "unspecified"
    quantity_text: str | None = None
    source_span: str | None = None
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


def _covered_terms(uncertainties: list[Uncertainty]) -> set[str]:
    return {
        term.lower() for unc in uncertainties for term in (find_vague_terms(unc.term) or [unc.term])
    }


def _missing_vague_terms(text: str, uncertainties: list[Uncertainty]) -> list[str]:
    vague_terms = find_vague_terms(text)
    if not vague_terms:
        return []
    covered = _covered_terms(uncertainties)
    return [term for term in vague_terms if term.lower() not in covered]


class DraftRecipe(BaseModel):
    """Unvalidated recipe schema used as LLM structured output before auto-repair.

    Why: Using DraftRecipe for LLM structured output lets repair_uncertainties() patch any
    forgotten Uncertainty fields without crashing a demo, while Recipe enforces strict coverage.
    """

    name: str
    servings: str | None = None
    intro: list[str] = Field(default_factory=list)
    ingredients: list[Ingredient] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    steps: list[RecipeStep] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    providers: dict[str, str] = Field(default_factory=dict)
    job_id: str = ""

    @property
    def uncertainty_count(self) -> int:
        """Return total number of uncertainty flags across steps and ingredients."""
        return sum(len(s.uncertainties) for s in self.steps) + sum(
            len(i.uncertainties) for i in self.ingredients
        )


class Recipe(DraftRecipe):
    """Validated recipe contract enforcing uncertainty coverage for all vague terms."""

    @model_validator(mode="after")
    def _validate_vague_coverage(self) -> Recipe:
        for idx, ing in enumerate(self.ingredients):
            missing = _missing_vague_terms(ing.qty, ing.uncertainties)
            if missing:
                raise ValueError(
                    f"Ingredient {idx} ('{ing.item}', qty='{ing.qty}') is missing Uncertainty "
                    f"coverage for vague terms: {missing}"
                )

        for step in self.steps:
            missing = _missing_vague_terms(step.spoken, step.uncertainties)
            if missing:
                raise ValueError(
                    f"Step {step.step_number} (spoken='{step.spoken}') is missing Uncertainty "
                    f"coverage for vague terms: {missing}"
                )

        return self


def _fill_missing_uncertainties(
    text: str,
    uncertainties: list[Uncertainty],
    target: str,
    extra_meta: dict[str, object],
) -> int:
    repaired = 0
    for term in _missing_vague_terms(text, uncertainties):
        uncertainties.append(
            Uncertainty(term=term, interpretation=None, evidence=None, confidence="low")
        )
        repaired += 1
        logger.warning(
            "uncertainty_autorepaired",
            extra={"extra_data": {"target": target, "term": term, **extra_meta}},
        )
    return repaired


def repair_uncertainties(draft: DraftRecipe) -> Recipe:
    """Ensure every vague term in ingredients/steps has an Uncertainty, then validate."""
    repaired_count = 0
    for ing in draft.ingredients:
        repaired_count += _fill_missing_uncertainties(
            ing.qty, ing.uncertainties, target="ingredient", extra_meta={"item": ing.item}
        )
    for step in draft.steps:
        repaired_count += _fill_missing_uncertainties(
            step.spoken,
            step.uncertainties,
            target="step",
            extra_meta={"step_number": step.step_number},
        )

    if repaired_count:
        logger.info(
            "uncertainty_autorepair_summary",
            extra={"extra_data": {"repaired_count": repaired_count}},
        )

    return Recipe.model_validate(draft.model_dump())
