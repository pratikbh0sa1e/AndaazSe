"""Rule-based local recipe synthesizer (offline/no-AWS mode)."""

from __future__ import annotations

import re

from andaaz.logging_conf import get_logger, log_stage
from andaaz.schemas import (
    DraftRecipe,
    Ingredient,
    Recipe,
    RecipeStep,
    Segment,
    Uncertainty,
    VisualEvent,
    repair_uncertainties,
)
from andaaz.utils.vague import find_vague_matches

logger = get_logger("providers.agent_local")

GARBLED_EVIDENCE = "transcript may be garbled"

_SENSORY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bjab tak\b[^.?!।,]*?\bna ho(?:\s+jaye)?\b", re.IGNORECASE),
    re.compile(r"जब तक[^.?!।]*"),
    re.compile(r"\buntil\b[^.?!।,]*", re.IGNORECASE),
    re.compile(
        r"\b(?:gehre\s+laal|laal\s+rang|golden\s+brown|sunehra|ghee\s+chhod|"
        r"tel\s+chhod|khushboo|aroma|ubal|boil|thick|gaadha|soft|naram|"
        r"garam|sizzle|shimmer)\b[^.?!।,]*",
        re.IGNORECASE,
    ),
    re.compile(r"(?:गहरे\s+लाल|लाल\s+लाल|सुनहरा|दरदरा(?:\s+पीस)?|सॉफ्ट|नरम|खुशबू)[^.?!।,]*"),
)

# Genuine Roman/English/Devanagari ingredient vocabulary (no clip-specific ASR typos).
_INGREDIENT_ALIASES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("gajar", "carrot", "carrots", "गाजर"), "Gajar (carrots)"),
    (("ghee", "घी"), "Ghee"),
    (("doodh", "milk", "दूध"), "Doodh (milk)"),
    (("cheeni", "sugar", "चीनी"), "Cheeni (sugar)"),
    (("mishri", "मिश्री"), "Mishri (rock sugar)"),
    (("paneer", "पनीर"), "Paneer"),
    (("khoya", "mawa", "खोया", "मावा"), "Khoya / Mawa"),
    (("elaichi", "cardamom", "इलायची"), "Elaichi (cardamom)"),
    (("kaju", "cashew", "काजू"), "Kaju (cashews)"),
    (("badam", "almond", "बादाम"), "Badam (almonds)"),
    (("pista", "पिस्ता"), "Pista (pistachios)"),
    (("kishmish", "raisins", "किशमिश"), "Kishmish (raisins)"),
    (("namak", "salt", "नमक"), "Namak (salt)"),
    (("pani", "water", "पानी"), "Pani (water)"),
    (("tel", "oil", "तेल"), "Tel (oil)"),
)

_TOOL_ALIASES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("kadhai", "kadai", "कड़ाही", "कढ़ाई"), "kadhai"),
    (("pressure cooker", "cooker", "कुकर"), "pressure cooker"),
    (("peeler", "पीलर"), "peeler"),
    (("masher", "मैशर"), "masher"),
    (("mixer", "मिक्सी"), "mixer jar"),
    (("pan", "पैन"), "pan"),
    (("patila", "pot", "पतीला"), "pot"),
    (("karchi", "spatula", "spoon", "कड़छी", "चम्मच"), "spoon"),
    (("kaddukas", "grater", "कद्दूकस"), "grater"),
    (("bowl", "कटोरा", "बाउल"), "bowl"),
)

_EXACT_QTY_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:kg|g|gm|gms|grams|ml|l|cup|cups|tbsp|tsp|spoon|spoons)\b",
    re.IGNORECASE,
)


def _to_uncertainties(text: str) -> list[Uncertainty]:
    return [
        Uncertainty(
            term=match.term,
            interpretation=None,
            evidence=GARBLED_EVIDENCE if match.fuzzy else None,
            confidence="low",
        )
        for match in find_vague_matches(text)
    ]


def group_segments_by_pause(
    segments: list[Segment],
    pause_threshold_s: float = 1.0,
) -> list[Segment]:
    """Merge consecutive transcript segments separated by short pauses."""
    if not segments:
        return []
    ordered = sorted(segments, key=lambda s: s.start)
    grouped: list[Segment] = [ordered[0].model_copy()]
    for seg in ordered[1:]:
        prev = grouped[-1]
        if seg.start - prev.end <= pause_threshold_s and len(prev.text) < 180:
            prev.end = max(prev.end, seg.end)
            prev.text = f"{prev.text.rstrip()} {seg.text.lstrip()}".strip()
        else:
            grouped.append(seg.model_copy())
    return grouped


def split_actions(text: str) -> list[str]:
    """Split a multi-sentence/multi-clause commentary into one action per step."""
    parts = [
        p.strip()
        for p in re.split(r"(?<=[.?!।])\s+|\s+(?:phir|fir|then|फिर)\s+", text)
        if p.strip()
    ]
    return parts or [text.strip()]


def extract_sensory_cues(text: str) -> list[str]:
    """Extract Hinglish/Hindi/English sensory cues from spoken commentary."""
    cues: list[str] = []
    seen: set[str] = set()
    for pat in _SENSORY_PATTERNS:
        for match in pat.finditer(text):
            phrase = match.group(0).strip(" ,.।")
            key = phrase.lower()
            if phrase and key not in seen:
                seen.add(key)
                cues.append(phrase)
    return cues


def _contains_alias(lower_text: str, alias: str) -> bool:
    if alias.isascii():
        return re.search(rf"\b{re.escape(alias)}\b", lower_text) is not None
    return alias in lower_text


def extract_ingredients(segments: list[Segment]) -> list[Ingredient]:
    """Extract ingredients keeping qty as canonical vague term or exact spoken metric."""
    found: dict[str, Ingredient] = {}
    for seg in segments:
        clauses = re.split(r"[,.;?!।]+|\band\b|\baur\b|और", seg.text, flags=re.IGNORECASE)
        for clause in clauses:
            lower = clause.lower()
            for aliases, label in _INGREDIENT_ALIASES:
                if label in found or not any(_contains_alias(lower, a) for a in aliases):
                    continue
                vague_matches = find_vague_matches(clause)
                exact_match = _EXACT_QTY_RE.search(clause)
                if vague_matches:
                    # Use canonical vague term in qty; raw ASR wording stays in step.spoken.
                    qty = vague_matches[0].term
                    uncertainties = [
                        Uncertainty(
                            term=m.term,
                            interpretation=None,
                            evidence=GARBLED_EVIDENCE if m.fuzzy else None,
                            confidence="low",
                        )
                        for m in vague_matches
                    ]
                elif exact_match:
                    qty = exact_match.group(0).strip()
                    uncertainties = []
                else:
                    qty = "as needed"
                    uncertainties = [Uncertainty(term="as needed", confidence="low")]

                found[label] = Ingredient(item=label, qty=qty, uncertainties=uncertainties)

    if found:
        return list(found.values())
    return [
        Ingredient(
            item="Ingredients per spoken transcript",
            qty="andaza",
            uncertainties=[Uncertainty(term="andaza", confidence="low")],
        )
    ]


def extract_tools(segments: list[Segment]) -> list[str]:
    """Extract cooking tools mentioned in the transcript (Roman or Devanagari)."""
    full_text = " ".join(s.text.lower() for s in segments)
    tools = [
        label
        for aliases, label in _TOOL_ALIASES
        if any(_contains_alias(full_text, a) for a in aliases)
    ]
    return tools or ["kadhai"]


class LocalAgentProvider:
    """Rule-based offline recipe synthesizer that never invents quantities or visual evidence."""

    name = "local"

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],  # noqa: ARG002 - satisfies AgentProvider; local mode ignores stub vision
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        """Build a validated Recipe from transcript segments using deterministic rules."""
        with log_stage(logger, "agent", provider=self.name) as meta:
            grouped = group_segments_by_pause(segments)
            steps: list[RecipeStep] = []
            step_num = 1
            for seg in grouped:
                for action_text in split_actions(seg.text):
                    steps.append(
                        RecipeStep(
                            step_number=step_num,
                            instruction=action_text,
                            spoken=action_text,
                            start=seg.start,
                            end=seg.end,
                            cues=extract_sensory_cues(action_text),
                            uncertainties=_to_uncertainties(action_text),
                        )
                    )
                    step_num += 1

            notes = ["Generated with local rule-based agent; vague quantities preserved."]
            if providers.get("vision") == "local":
                notes.append("No visual analysis (local mode); no visual evidence claimed.")

            draft = DraftRecipe(
                name="Dadi's Hinglish Recipe (Local Mode)",
                servings="As prepared in video",
                ingredients=extract_ingredients(segments),
                tools=extract_tools(segments),
                steps=steps,
                notes=notes,
                providers=providers,
                job_id=job_id,
            )
            recipe = repair_uncertainties(draft)
            meta["steps"] = len(recipe.steps)
            meta["ingredients"] = len(recipe.ingredients)
            meta["uncertainties"] = recipe.uncertainty_count
            return recipe
