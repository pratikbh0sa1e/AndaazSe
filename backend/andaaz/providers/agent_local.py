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
    SentenceKind,
    Uncertainty,
    VisualEvent,
    repair_uncertainties,
)
from andaaz.utils.alignment import build_sentences
from andaaz.utils.quantities import (
    parse_explicit_quantities,
    verify_quantity_grounding,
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


_COOKING_VERBS: tuple[str, ...] = (
    "heat",
    "add",
    "mix",
    "cook",
    "stir",
    "peel",
    "grate",
    "mash",
    "boil",
    "fry",
    "roast",
    "grind",
    "daal",
    "daalo",
    "bhuno",
    "pakao",
    "milao",
    "kaat",
    "chheel",
    "ubalo",
    "पका",
    "डाल",
    "भून",
    "मिला",
    "काट",
    "छील",
    "छिलके",
    "मैश",
    "पीस",
    "गर्म",
    "उबाल",
)

_ASIDE_KEYWORDS: tuple[str, ...] = (
    "subscribe",
    "comment",
    "save",
    "share",
    "like",
    "bye",
    "सब्सक्राइब",
    "कमेंट",
    "सेव",
    "शेयर",
    "बाय",
    "सीजन",
)


def classify_sentence(text: str, has_seen_cooking: bool) -> SentenceKind:
    """Classify a sentence as intro, action, ingredient_mention, or aside."""
    lower = text.lower()
    if any(_contains_alias(lower, kw) for kw in _ASIDE_KEYWORDS):
        return "aside"
    has_verb = any(_contains_alias(lower, v) for v in _COOKING_VERBS)
    has_ing = any(_contains_alias(lower, a) for aliases, _ in _INGREDIENT_ALIASES for a in aliases)
    if not has_seen_cooking and not has_verb:
        return "intro"
    if has_verb:
        return "action"
    if has_ing:
        return "ingredient_mention"
    return "aside" if has_seen_cooking else "intro"


def _contains_alias(lower_text: str, alias: str) -> bool:
    if alias.isascii():
        return re.search(rf"\b{re.escape(alias)}\b", lower_text) is not None
    return alias in lower_text


def _bind_quantity_in_sentence(
    text: str,
    source_span: str,
) -> tuple[str, str, str | None, list[Uncertainty]]:
    """Determine (display_qty, quantity_kind, quantity_text, uncertainties) for a sentence."""
    parsed = parse_explicit_quantities(text)
    if parsed:
        chosen = parsed[0]
        uncertainties = (
            [Uncertainty(term="lagbhag", interpretation=chosen.text, confidence="low")]
            if chosen.kind == "approximate"
            else []
        )
        return chosen.text, chosen.kind, chosen.text, uncertainties

    vague_matches = find_vague_matches(text)
    if vague_matches:
        chosen_v = vague_matches[0]
        uncertainties = [
            Uncertainty(
                term=m.term,
                interpretation=None,
                evidence=GARBLED_EVIDENCE if m.fuzzy else None,
                confidence="low",
            )
            for m in vague_matches
        ]
        # Display canonical vague term in qty; raw wording remains in step.spoken.
        return chosen_v.term, "vague", chosen_v.term, uncertainties

    del source_span
    return "not stated", "unspecified", None, []


def _find_adjacent_quantity(
    segments: list[Segment],
    idx: int,
) -> tuple[str, str, str | None, list[Uncertainty]] | None:
    for n_idx in (idx - 1, idx + 1):
        if not (0 <= n_idx < len(segments)):
            continue
        parsed = parse_explicit_quantities(segments[n_idx].text)
        if not parsed:
            continue
        qty_text = parsed[0].text
        kind = parsed[0].kind
        uncs = (
            [Uncertainty(term="lagbhag", interpretation=qty_text, confidence="low")]
            if kind == "approximate"
            else []
        )
        return qty_text, kind, qty_text, uncs
    return None


def _build_ingredient(
    label: str,
    clause: str,
    segments: list[Segment],
    idx: int,
) -> Ingredient:
    seg = segments[idx]
    span_label = f"s{idx}:{seg.start:.1f}-{seg.end:.1f}s"
    qty, kind, qty_text, uncertainties = _bind_quantity_in_sentence(clause, span_label)
    if kind == "unspecified":
        adj = _find_adjacent_quantity(segments, idx)
        if adj is not None:
            qty, kind, qty_text, uncertainties = adj

    ing = Ingredient(
        item=label,
        qty=qty,
        quantity_kind=kind,  # type: ignore[arg-type]
        quantity_text=qty_text,
        source_span=span_label,
        uncertainties=uncertainties,
    )
    if kind in {"exact", "approximate"} and qty_text:
        context_span = " ".join(
            segments[n_idx].text for n_idx in (idx - 1, idx, idx + 1) if 0 <= n_idx < len(segments)
        )
        ing = verify_quantity_grounding(ing, context_span)
    return ing


def extract_ingredients(segments: list[Segment]) -> list[Ingredient]:
    """Extract ingredients bound to the nearest quantity in the same or adjacent sentence."""
    found: dict[str, Ingredient] = {}
    for idx, seg in enumerate(segments):
        clauses = re.split(r"[,.;?!।]+|\band\b|\baur\b|और", seg.text, flags=re.IGNORECASE)
        for clause in clauses:
            lower = clause.lower()
            for aliases, label in _INGREDIENT_ALIASES:
                if label in found or not any(_contains_alias(lower, a) for a in aliases):
                    continue
                found[label] = _build_ingredient(label, clause, segments, idx)

    if found:
        return list(found.values())
    return [
        Ingredient(
            item="Ingredients per spoken transcript",
            qty="not stated",
            quantity_kind="unspecified",
            uncertainties=[],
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
            grouped = build_sentences(segments)
            steps: list[RecipeStep] = []
            intro: list[str] = []
            has_seen_cooking = False
            for seg in grouped:
                kind = classify_sentence(seg.text, has_seen_cooking=has_seen_cooking)
                seg.kind = kind
                if kind == "intro":
                    intro.append(seg.text)
                    continue
                if kind != "action":
                    if kind == "ingredient_mention":
                        has_seen_cooking = True
                    continue
                has_seen_cooking = True
                steps.append(
                    RecipeStep(
                        step_number=len(steps) + 1,
                        instruction=seg.text,
                        spoken=seg.text,
                        start=seg.start,
                        end=seg.end,
                        cues=extract_sensory_cues(seg.text),
                        uncertainties=_to_uncertainties(seg.text),
                    )
                )

            notes = ["Generated with local rule-based agent; vague quantities preserved."]
            if intro:
                notes.append(f"Intro omitted from steps ({len(intro)} sentence(s)).")
            if providers.get("vision") == "local":
                notes.append("No visual analysis (local mode); no visual evidence claimed.")

            draft = DraftRecipe(
                name="Dadi's Hinglish Recipe (Local Mode)",
                servings="As prepared in video",
                intro=intro,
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
