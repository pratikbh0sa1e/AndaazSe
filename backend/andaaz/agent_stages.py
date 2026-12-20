"""Three-stage LLM extraction contracts and post-LLM validators (Part 10D).

Stages are decoupled from Strands/Bedrock so every validator and retry path can be tested
offline with fake LLM outputs under the AWS gate.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, Field

from andaaz.errors import ProviderError
from andaaz.logging_conf import get_logger
from andaaz.schemas import (
    DraftRecipe,
    Ingredient,
    Recipe,
    RecipeStep,
    Segment,
    SentenceKind,
    Uncertainty,
    VisualEvent,
    repair_uncertainties,
)
from andaaz.utils.quantities import verify_quantity_grounding
from andaaz.utils.vague import find_vague_terms

logger = get_logger("agent_stages")

_DIGIT_RE = re.compile(r"[\d\u0966-\u096F]+(?:\.[\d\u0966-\u096F]+)?")
T = TypeVar("T")

STAGE1_NORMALIZATION_PROMPT = (
    "Stage 1 (minimal-edit normalization): Fix obvious ASR mis-hearings and code-mixed spelling "
    "using neighbouring sentences and any secondary hypothesis. Never delete vague terms, never "
    "introduce numbers absent from all hypotheses, and keep the raw text untouched in `spoken`."
)
STAGE2_SEGMENTATION_PROMPT = (
    "Stage 2 (segmentation): Classify EVERY sentence index 0..N-1 as intro, action, "
    "ingredient_mention, or aside. Greeting/hook lines ('Aaj hum banayenge...', 'no grating "
    "needed') MUST be kind='intro', NEVER kind='action'. Every sentence where an ingredient is "
    "added, mixed, heated, tempered, sautéed, stuffed, shaped, baked, or cooked (including "
    "short phrases naming spices/veggies while adding them to the pan) MUST be kind='action' "
    "with a clear beginner-friendly English `instruction` and sensory `cues` aligned with visual "
    "events. Use kind='aside' ONLY for closing serve/subscribe remarks. Every item in `ranges` "
    "MUST include exact keys: `start_idx` (int), `end_idx` (int), `kind`, `instruction`, and "
    "`cues`. Group contiguous action sentences into ordered, non-overlapping index ranges. Every "
    "index 0..N-1 must appear in `ranges` or `dropped_indices`. Do NOT emit timestamps."
)
STAGE3_EXTRACTION_PROMPT = (
    "Stage 3 (ingredients & quantities): This is an Indian/Hinglish cooking video. Extract ONLY "
    "the dish `name`, `tools`, `notes`, and `ingredients` explicitly present in the provided "
    "Sentences or Visual events—NEVER invent unrelated Western dishes or ingredients (like beef, "
    "bacon, broth, paprika, or thyme). Every ingredient's `source_span` MUST be copied verbatim "
    "from the Sentences. Use verbatim `quantity_text` and `quantity_kind` "
    "(exact|approximate|vague|unspecified). Never convert units and never invent numbers."
)


class NormalizedSentence(BaseModel):
    """Output of Stage 1 minimal-edit normalization for one sentence index."""

    index: int = Field(ge=0, description="0-based sentence index matching input.")
    spoken: str = Field(description="Exact raw ASR text untouched.")
    normalized: str = Field(description="Minimally cleaned Hinglish text preserving vague terms.")


class NormalizationPlan(BaseModel):
    """Stage 1 output covering the transcript sentences."""

    sentences: list[NormalizedSentence] = Field(
        default_factory=list,
        description="Normalized entries for each sentence index.",
    )


class StepRange(BaseModel):
    """Output of Stage 2 grouping sentence indices into one step (no LLM timestamps)."""

    start_idx: int = Field(ge=0, description="Inclusive start sentence index.")
    end_idx: int = Field(ge=0, description="Inclusive end sentence index (>= start_idx).")
    kind: SentenceKind = Field(
        default="action",
        description="intro for hooks/greetings, action for cooking steps, aside for closing CTA.",
    )
    instruction: str = Field(
        description="Clear beginner-friendly English cooking instruction for this step."
    )
    cues: list[str] = Field(
        default_factory=list,
        description="Sensory/visual cues observed for this step.",
    )


class SegmentationPlan(BaseModel):
    """Stage 2 output listing ordered sentence ranges and any explicitly dropped indices."""

    ranges: list[StepRange] = Field(
        default_factory=list,
        description="Ordered, non-overlapping ranges covering intro and cooking action sentences.",
    )
    dropped_indices: list[int] = Field(
        default_factory=list,
        description="Indices explicitly excluded as filler/off-topic.",
    )


class ExtractionPlan(BaseModel):
    """Stage 3 output listing ingredients and tools with source spans."""

    name: str = Field(default="Dadi's Hinglish Recipe", description="Dish title.")
    servings: str | None = Field(default=None, description="Estimated servings if stated.")
    ingredients: list[Ingredient] = Field(
        default_factory=list,
        description="Ingredients with Dadi's original qty and verbatim source_span.",
    )
    tools: list[str] = Field(default_factory=list, description="Utensils/tools mentioned.")
    notes: list[str] = Field(default_factory=list)


def _extract_numbers(text: str) -> set[str]:
    return set(_DIGIT_RE.findall(text))


def validate_normalization(
    plan: NormalizationPlan,
    alt_hypotheses: list[str] | None = None,
) -> list[str]:
    """Ensure Stage 1 preserves vague terms and never introduces ungrounded numbers."""
    violations: list[str] = []
    alt_numbers = _extract_numbers(" ".join(alt_hypotheses or []))
    for item in plan.sentences:
        raw_vague = set(find_vague_terms(item.spoken))
        norm_vague = set(find_vague_terms(item.normalized))
        dropped = sorted(raw_vague - norm_vague)
        if dropped:
            violations.append(f"Sentence {item.index} dropped vague terms: {dropped}")

        allowed_nums = _extract_numbers(item.spoken) | alt_numbers
        new_nums = sorted(_extract_numbers(item.normalized) - allowed_nums)
        if new_nums:
            violations.append(f"Sentence {item.index} introduced ungrounded numbers: {new_nums}")
    return violations


def validate_segmentation(
    plan: SegmentationPlan,
    num_sentences: int,
    require_full_coverage: bool = True,
) -> list[str]:
    """Ensure Stage 2 step ranges are in bounds, ordered, non-overlapping, and complete."""
    violations: list[str] = []
    covered: set[int] = set(plan.dropped_indices)
    prev_end = -1
    for idx, rng in enumerate(plan.ranges):
        if rng.start_idx > rng.end_idx:
            violations.append(f"Range {idx} start_idx ({rng.start_idx}) > end_idx ({rng.end_idx})")
        if rng.end_idx >= num_sentences:
            violations.append(
                f"Range {idx} end_idx ({rng.end_idx}) out of bounds (n={num_sentences})"
            )
        if rng.start_idx <= prev_end:
            violations.append(
                f"Range {idx} ({rng.start_idx}-{rng.end_idx}) overlaps/reorders prev_end={prev_end}"
            )
        prev_end = max(prev_end, rng.end_idx)
        for s_idx in range(rng.start_idx, min(rng.end_idx + 1, num_sentences)):
            covered.add(s_idx)

    if require_full_coverage:
        missing = [i for i in range(num_sentences) if i not in covered]
        if missing:
            violations.append(
                f"Missing sentence indices not in ranges or dropped_indices: {missing}"
            )
    if num_sentences > 0 and not any(
        r.kind in {"action", "ingredient_mention"} for r in plan.ranges
    ):
        violations.append("SegmentationPlan must include at least one action step.")
    return violations


_HALLUCINATED_WESTERN_TERMS = frozenset(
    {"beef", "pork", "bacon", "ham", "steak", "stew", "lamb", "veal", "turkey", "venison"}
)


def validate_and_ground_extraction(
    plan: ExtractionPlan,
    transcript_text: str,
) -> tuple[ExtractionPlan, list[str]]:
    """Ground dish name, notes, ingredients, and quantities against the transcript."""
    violations: list[str] = []
    grounded_ingredients: list[Ingredient] = []
    lowered_corpus = transcript_text.lower()
    ungrounded_items: list[str] = []

    for ing in plan.ingredients:
        if ing.source_span:
            span_ok = ing.source_span.lower() in lowered_corpus
            item_ok = ing.item.lower() in lowered_corpus
            if not span_ok and not item_ok:
                ungrounded_items.append(ing.item)
                continue
        if ing.quantity_text and ing.quantity_text not in transcript_text:
            violations.append(
                f"Ingredient '{ing.item}' ungrounded quantity_text '{ing.quantity_text}'"
            )
        grounded_ingredients.append(verify_quantity_grounding(ing, transcript_text))

    if ungrounded_items:
        violations.append(
            f"Removed hallucinated ingredients not found in transcript: {ungrounded_items}"
        )

    safe_name = plan.name
    for term in _HALLUCINATED_WESTERN_TERMS:
        if term in safe_name.lower() and term not in lowered_corpus:
            violations.append(f"Hallucinated dish name '{safe_name}' (ungrounded '{term}').")
            safe_name = "Dadi's Hinglish Recipe"
            break

    safe_notes = [
        note
        for note in plan.notes
        if not any(
            t in note.lower() and t not in lowered_corpus for t in _HALLUCINATED_WESTERN_TERMS
        )
    ]

    return (
        plan.model_copy(
            update={"name": safe_name, "ingredients": grounded_ingredients, "notes": safe_notes}
        ),
        violations,
    )


def run_with_single_retry(
    stage_name: str,
    invoke: Callable[[str | None], T],
    validate: Callable[[T], list[str]],
    raise_on_failure: bool = True,
) -> tuple[T, list[str]]:
    """Run a stage validator; on violation retry once with the error message."""
    result = invoke(None)
    violations = validate(result)
    if not violations:
        return result, []

    error_msg = "; ".join(violations)
    logger.warning(
        "llm_stage_validation_retry",
        extra={"stage": "agent", "extra_data": {"substage": stage_name, "error": error_msg}},
    )
    retried = invoke(error_msg)
    retry_violations = validate(retried)
    if retry_violations and raise_on_failure:
        raise ProviderError(
            service="bedrock",
            code="StageValidationFailed",
            retryable=False,
            message=f"{stage_name} failed validation after retry: {'; '.join(retry_violations)}",
        )
    return retried, retry_violations


def _attach_visual_evidence(
    start: float,
    end: float,
    events: list[VisualEvent],
) -> list[str]:
    return [ev.description for ev in events if start <= ev.timestamp <= end]


def assemble_recipe_from_stages(
    sentences: list[Segment],
    norm_plan: NormalizationPlan,
    seg_plan: SegmentationPlan,
    ext_plan: ExtractionPlan,
    events: list[VisualEvent],
    job_id: str,
    providers: dict[str, str],
) -> Recipe:
    """Compute step timestamps from word timings, attach visual evidence, and repair/validate."""
    norm_by_idx = {item.index: item for item in norm_plan.sentences}
    intro: list[str] = []
    steps: list[RecipeStep] = []
    for rng in seg_plan.ranges:
        if rng.start_idx >= len(sentences):
            continue
        end_idx = min(rng.end_idx, len(sentences) - 1)
        span_sents = sentences[rng.start_idx : end_idx + 1]
        spoken = " ".join(s.text for s in span_sents).strip()
        if rng.kind == "intro":
            intro.append(spoken)
            continue
        if rng.kind not in {"action", "ingredient_mention"}:
            continue

        start_s = span_sents[0].start
        end_s = span_sents[-1].end
        norm_text = " ".join(
            norm_by_idx[i].normalized if i in norm_by_idx else sentences[i].text
            for i in range(rng.start_idx, end_idx + 1)
        ).strip()
        visual_notes = _attach_visual_evidence(start_s, end_s, events)
        uncertainties = [
            Uncertainty(
                term=term,
                evidence="; ".join(visual_notes) if visual_notes else None,
                confidence="low",
            )
            for term in find_vague_terms(spoken)
        ]
        steps.append(
            RecipeStep(
                step_number=len(steps) + 1,
                instruction=rng.instruction or norm_text,
                spoken=spoken,
                start=start_s,
                end=end_s,
                cues=list(rng.cues),
                uncertainties=uncertainties,
            )
        )

    draft = DraftRecipe(
        name=ext_plan.name,
        servings=ext_plan.servings,
        intro=intro,
        ingredients=ext_plan.ingredients,
        tools=ext_plan.tools,
        steps=steps,
        notes=ext_plan.notes,
        providers=providers,
        job_id=job_id,
    )
    return repair_uncertainties(draft)
