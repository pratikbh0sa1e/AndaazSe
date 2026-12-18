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
    re.compile(r"\bjab tak\b[^.?!,]*?\bna ho(?:\s+jaye)?\b", re.IGNORECASE),
    re.compile(r"\buntil\b[^.?!,]*", re.IGNORECASE),
    re.compile(
        r"\b(?:gehre\s+laal|laal\s+rang|golden\s+brown|sunehra|ghee\s+chhod|"
        r"tel\s+chhod|khushboo|aroma|ubal|boil|thick|gaadha|soft|naram|"
        r"garam|sizzle|shimmer)\b[^.?!,]*",
        re.IGNORECASE,
    ),
)

_KNOWN_INGREDIENTS: tuple[str, ...] = (
    "gajar",
    "carrot",
    "carrots",
    "ghee",
    "doodh",
    "milk",
    "cheeni",
    "sugar",
    "khoya",
    "mawa",
    "elaichi",
    "cardamom",
    "kaju",
    "cashew",
    "badam",
    "almond",
    "pista",
    "kishmish",
    "raisins",
    "namak",
    "salt",
    "pani",
    "water",
    "tel",
    "oil",
)

_VAGUE_PHRASE_RE = re.compile(
    r"\b(?:thoda\s+sa|thodha\s+sa|thoda|thodha|andaza\s+se|andaja\s+se|andaaz\s+se|"
    r"andaza|andaja|kuchh|kuch|chutki\s+bhar|chutki|as\s+needed|jitna\s+chahiye|"
    r"swad\s+anusar|swaad\s+anusar|aankh\s+se\s+dekh\s+ke)\b",
    re.IGNORECASE,
)
_EXACT_QTY_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:kg|g|gm|gms|grams|ml|l|cup|cups|tbsp|tsp|spoon|spoons)\b",
    re.IGNORECASE,
)

_KNOWN_TOOLS: tuple[str, ...] = (
    "kadhai",
    "kadai",
    "pan",
    "patila",
    "pot",
    "karchi",
    "spatula",
    "spoon",
    "kaddukas",
    "grater",
    "bowl",
    "pressure cooker",
    "cooker",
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
        p.strip() for p in re.split(r"(?<=[.?!])\s+|\s+(?:phir|fir|then)\s+", text) if p.strip()
    ]
    return parts or [text.strip()]


def extract_sensory_cues(text: str) -> list[str]:
    """Extract Hinglish/English sensory cues from spoken commentary."""
    cues: list[str] = []
    seen: set[str] = set()
    for pat in _SENSORY_PATTERNS:
        for match in pat.finditer(text):
            phrase = match.group(0).strip(" ,.")
            key = phrase.lower()
            if phrase and key not in seen:
                seen.add(key)
                cues.append(phrase)
    return cues


def extract_ingredients(segments: list[Segment]) -> list[Ingredient]:
    """Extract ingredients and preserve Dadi's original vague or exact quantity wording."""
    found: dict[str, Ingredient] = {}
    for seg in segments:
        clauses = re.split(r"[,.;?!]+|\band\b|\baur\b", seg.text, flags=re.IGNORECASE)
        for clause in clauses:
            lower = clause.lower()
            for item in _KNOWN_INGREDIENTS:
                if not re.search(rf"\b{re.escape(item)}\b", lower):
                    continue
                vague_match = _VAGUE_PHRASE_RE.search(clause)
                exact_match = _EXACT_QTY_RE.search(clause)
                if vague_match:
                    qty = vague_match.group(0).strip()
                elif exact_match:
                    qty = exact_match.group(0).strip()
                else:
                    qty = "as needed"

                key = item.lower()
                if key not in found:
                    vague_terms = find_vague_terms(qty)
                    uncertainties = [
                        Uncertainty(
                            term=t,
                            interpretation=None,
                            evidence=None,
                            confidence="low",
                        )
                        for t in vague_terms
                    ]
                    found[key] = Ingredient(
                        item=item.capitalize(),
                        qty=qty,
                        uncertainties=uncertainties,
                    )
    return list(found.values()) or [
        Ingredient(item="Ingredients per spoken transcript", qty="andaza se")
    ]


def extract_tools(segments: list[Segment]) -> list[str]:
    """Extract cooking tools mentioned in the transcript."""
    full_text = " ".join(s.text.lower() for s in segments)
    tools = [t for t in _KNOWN_TOOLS if re.search(rf"\b{re.escape(t)}\b", full_text)]
    return tools or ["kadhai"]


class LocalAgentProvider:
    """Rule-based offline recipe synthesizer that never invents quantities or visual evidence."""

    name = "local"

    def synthesize_recipe(
        self,
        segments: list[Segment],
        events: list[VisualEvent],
        job_id: str,
        providers: dict[str, str],
    ) -> Recipe:
        """Build a validated Recipe from transcript segments using deterministic rules."""
        with log_stage(logger, "agent", provider=self.name) as meta:
            grouped = group_segments_by_pause(segments)
            steps: list[RecipeStep] = []
            step_num = 1
            for seg in grouped:
                actions = split_actions(seg.text)
                for action_text in actions:
                    cues = extract_sensory_cues(action_text)
                    vague_terms = find_vague_terms(action_text)
                    uncertainties = [
                        Uncertainty(
                            term=term,
                            interpretation=None,
                            evidence=None,
                            confidence="low",
                        )
                        for term in vague_terms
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
            meta["uncertainties"] = sum(len(s.uncertainties) for s in recipe.steps) + sum(
                len(i.uncertainties) for i in recipe.ingredients
            )
            return recipe
