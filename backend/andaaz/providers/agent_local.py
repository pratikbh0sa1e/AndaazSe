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
from andaaz.utils.vague import find_vague_terms

logger = get_logger("providers.agent_local")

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
    re.compile(
        r"(?:गहरे\s+लाल|लाल\s+लाल|सुनहरा|दरदरा(?:\s+पीस)?|बड़िया\s+सोफ्थ|बढ़िया\s+सॉफ्ट|सोफ्थ|सोफ्ट|सॉफ्ट|नरम|खुशबू)[^.?!।,]*"
    ),
)

_INGREDIENT_ALIASES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("gajar", "carrot", "carrots", "गाजर", "काजर"), "Gajar (carrots)"),
    (("ghee", "घी"), "Ghee"),
    (("doodh", "milk", "दूध", "दूड"), "Doodh (milk)"),
    (("cheeni", "sugar", "चीनी"), "Cheeni (sugar)"),
    (("mishri", "मिश्री", "मिष्री"), "Mishri (rock sugar)"),
    (("paneer", "पनीर"), "Paneer"),
    (("khoya", "mawa", "खोया", "मावा"), "Khoya / Mawa"),
    (("elaichi", "cardamom", "इलायची"), "Elaichi (cardamom)"),
    (("kaju", "cashew", "काजू", "काजु"), "Kaju (cashews)"),
    (("badam", "almond", "बादाम", "बदाम"), "Badam (almonds)"),
    (("pista", "पिस्ता"), "Pista (pistachios)"),
    (("kishmish", "raisins", "किशमिश", "किस्मिस"), "Kishmish (raisins)"),
    (("namak", "salt", "नमक"), "Namak (salt)"),
    (("pani", "water", "पानी"), "Pani (water)"),
    (("tel", "oil", "तेल"), "Tel (oil)"),
)

_TOOL_ALIASES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("kadhai", "kadai", "कड़ाही", "कढ़ाई"), "kadhai"),
    (("pressure cooker", "cooker", "कुकर", "खुकर"), "pressure cooker"),
    (("peeler", "पीलर"), "peeler"),
    (("masher", "मैशर"), "masher"),
    (("mixer", "मिक्सी", "मिकसी"), "mixer jar"),
    (("pan", "पैन"), "pan"),
    (("patila", "pot", "पतीला"), "pot"),
    (("karchi", "spatula", "spoon", "कड़छी", "चम्मच"), "spoon"),
    (("kaddukas", "grater", "कद्दूकस"), "grater"),
    (("bowl", "कटोरा", "बाउल"), "bowl"),
)

_VAGUE_PHRASE_RE = re.compile(
    r"\b(?:thoda\s+sa|thodha\s+sa|thoda|thodha|andaza\s+se|andaja\s+se|andaaz\s+se|"
    r"andaza|andaja|kuchh|kuch|chutki\s+bhar|chutki|as\s+needed|jitna\s+chahiye|"
    r"swad\s+anusar|swaad\s+anusar|aankh\s+se\s+dekh\s+ke|lagbhag)\b|"
    r"(?:थोड़ा\s+सा|थोडा\s+सा|थोड़े\s+से|थोड़ी\s+सी|तोरे\s+से|अंदाज़ा\s+से|अंदाज़े\s+से|"
    r"चुटकी\s+भर|स्वाद\s+अनुसार|लगभग|लगबबक|थोड़ा|थोड़े|थोड़ी|कुछ|चुटकी)",
    re.IGNORECASE,
)
_EXACT_QTY_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:kg|g|gm|gms|grams|ml|l|cup|cups|tbsp|tsp|spoon|spoons)\b",
    re.IGNORECASE,
)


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
        for p in re.split(r"(?<=[.?!।])\s+|\s+(?:phir|fir|then|फिर|भीर)\s+", text)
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
    """Extract ingredients and preserve Dadi's original vague or exact quantity wording."""
    found: dict[str, Ingredient] = {}
    for seg in segments:
        clauses = re.split(r"[,.;?!।]+|\band\b|\baur\b|और", seg.text, flags=re.IGNORECASE)
        for clause in clauses:
            lower = clause.lower()
            for aliases, label in _INGREDIENT_ALIASES:
                if label in found or not any(_contains_alias(lower, a) for a in aliases):
                    continue
                vague_match = _VAGUE_PHRASE_RE.search(clause)
                exact_match = _EXACT_QTY_RE.search(clause)
                qty = (
                    vague_match.group(0).strip()
                    if vague_match
                    else (exact_match.group(0).strip() if exact_match else "as needed")
                )
                uncertainties = [
                    Uncertainty(term=t, interpretation=None, evidence=None, confidence="low")
                    for t in find_vague_terms(qty)
                ]
                found[label] = Ingredient(item=label, qty=qty, uncertainties=uncertainties)

    if found:
        return list(found.values())
    return [
        Ingredient(
            item="Ingredients per spoken transcript",
            qty="andaza se",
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
                    cues = extract_sensory_cues(action_text)
                    uncertainties = [
                        Uncertainty(
                            term=term,
                            interpretation=None,
                            evidence=None,
                            confidence="low",
                        )
                        for term in find_vague_terms(action_text)
                    ]
                    steps.append(
                        RecipeStep(
                            step_number=step_num,
                            instruction=action_text,
                            spoken=action_text,
                            start=seg.start,
                            end=seg.end,
                            cues=cues,
                            uncertainties=uncertainties,
                        )
                    )
                    step_num += 1

            ingredients = extract_ingredients(segments)
            tools = extract_tools(segments)
            notes = ["Generated with local rule-based agent; vague quantities preserved verbatim."]
            if providers.get("vision") == "local":
                notes.append("No visual analysis (local mode); no visual evidence claimed.")

            draft = DraftRecipe(
                name="Dadi's Hinglish Recipe (Local Mode)",
                servings="As prepared in video",
                ingredients=ingredients,
                tools=tools,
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
