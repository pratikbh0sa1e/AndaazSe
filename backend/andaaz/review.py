"""Apply the same evidence and transcript quality policy to every agent's output."""

from __future__ import annotations

import re

from andaaz.errors import InputError
from andaaz.schemas import Recipe, RecipeStep, Segment, Uncertainty, VisualEvent
from andaaz.utils.quantities import parse_explicit_quantities
from andaaz.utils.vague import find_vague_terms

# Conservative fill bands in units of the visible vessel, never absolute weights.
_BANDS = (
    (r"\b(three[ -]quarters?|3/4|75%)", "⅝–⅞"),
    (r"\b(quarter|1/4|25%)", "⅛–⅜"),
    (r"\b(half|1/2|50%)", "⅜–⅝"),
)
_UTENSIL = re.compile(r"\b(teaspoon|tablespoon|spoon|ladle|glass|cup|katori|karchi)\b", re.I)
_ADD = re.compile(r"\b(?:pour|add|daal|dalna)|डाल|मिला", re.I)


def _portion(event: VisualEvent) -> tuple[str, str] | None:
    cue = (event.portion_cue or "").lower()
    if not event.confidence or not cue or not _ADD.search(" ".join(event.actions)):
        return None
    if re.search(r"\b(not|no|empty|unknown|unclear)\b", cue):
        return None
    vessels = set(_UTENSIL.findall(" ".join(event.utensils).lower())) & set(_UTENSIL.findall(cue))
    if len(vessels) != 1:
        return None
    vessel = vessels.pop()
    for pattern, band in _BANDS:
        if re.search(pattern, cue):
            return f"~{band} of the visible {vessel}", f"{cue} at {event.timestamp:.1f}s"
    return None


def _apply_estimate(step: RecipeStep, events: list[VisualEvent], halwa_prior: bool) -> None:
    # A single frame cannot disambiguate multiple vague additions in a step.
    if len(step.uncertainties) != 1 or not _ADD.search(step.spoken):
        return
    u = step.uncertainties[0]
    if u.term not in {"thoda", "andaza"} or u.term not in find_vague_terms(step.spoken):
        return
    aligned = [
        e
        for e in events
        if step.start is not None
        and step.end is not None
        and step.start <= e.timestamp < step.end
        and e.confidence > 0
    ]
    portions = [p for e in aligned if (p := _portion(e))]
    if len(portions) == 1:
        u.interpretation, u.evidence = portions[0]
        u.confidence = "medium"
    elif not aligned and halwa_prior and re.search(r"\bghee\b|घी", step.spoken, re.I):
        u.interpretation = (
            "Typical culinary range (no visual confirmation): 2–4 tbsp ghee per kg of carrots"
        )
        u.evidence = None
        u.confidence = "low"


def _suspect_transcript(text: str) -> bool:
    # Hindi and English can legitimately alternate. Flag other scripts or repeated loops.
    letters = [c for c in text if c.isalpha()]
    unexpected = sum(not (c.isascii() or "\u0900" <= c <= "\u097f") for c in letters)
    return unexpected > 0 or bool(re.search(r"(?:^|\s)(\S+)(?:\s+\1){3,}(?:\s|$)", text))


def _check_step(step: RecipeStep, segments: list[Segment]) -> bool:
    if step.start is None or step.end is None:
        return True
    duration = step.end - step.start
    if duration <= 0 or len(step.spoken.split()) > max(5, duration * 7):
        step.start = step.end = None
        return True
    scores = [
        w.confidence
        for seg in segments
        for w in seg.words
        if w.confidence is not None and step.start <= w.start < step.end
    ]
    return _suspect_transcript(step.spoken) or bool(scores and sum(scores) / len(scores) < 0.70)


def _reset_estimates(uncertainties: list[Uncertainty]) -> None:
    # Provider-proposed quantities cannot substitute for an aligned frame.
    for u in uncertainties:
        if find_vague_terms(u.term):
            u.interpretation = None
            u.confidence = "low"


def review_recipe(
    recipe: Recipe, segments: list[Segment], events: list[VisualEvent], priors: bool
) -> Recipe:
    if not recipe.steps:
        raise InputError("No cooking steps recognized. Check speech clarity and Whisper language.")
    text = " ".join(s.text for s in segments)
    halwa_prior = priors and bool(re.search(r"gajar ka halwa|गाजर का हलवा", text, re.I))
    warnings = []
    if any(_suspect_transcript(s.text) for s in segments):
        warnings.append("Unusual script or repeated words detected. Check the transcript.")
    for ingredient in recipe.ingredients:
        _reset_estimates(ingredient.uncertainties)
    review_steps = []
    for step in recipe.steps:
        _reset_estimates(step.uncertainties)
        if _check_step(step, segments):
            review_steps.append(str(step.step_number))
            step.instruction = "Verify with the video — " + step.instruction
        else:
            _apply_estimate(step, events, halwa_prior)
    if review_steps:
        warnings.append("Check these steps against the audio: " + ", ".join(review_steps) + ".")
    warnings.extend(_ingredient_warnings(recipe, segments))
    if warnings:
        recipe.notes.insert(0, "Review needed — " + " ".join(warnings))
    return recipe


def _ingredient_warnings(recipe: Recipe, segments: list[Segment]) -> list[str]:
    warnings = []
    if any(i.item.startswith("Possible ") for i in recipe.ingredients):
        warnings.append("Confirm suggested ingredient names before cooking.")
    if not recipe.ingredients or all(i.quantity_kind == "unspecified" for i in recipe.ingredients):
        warnings.append("No reliable ingredient amounts were extracted.")
    amounts = {i.quantity_text or i.qty for i in recipe.ingredients}
    missing = list(
        dict.fromkeys(
            q.text
            for s in segments
            for q in parse_explicit_quantities(s.text)
            if q.text not in amounts
        )
    )
    if missing:
        warnings.append("Unmatched amounts in the transcript: " + ", ".join(missing) + ".")
    return warnings
