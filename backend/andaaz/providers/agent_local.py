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
    (("gajar", "gaajar", "carrot", "carrots", "गाजर"), "Gajar (carrots)"),
    (("kesar", "saffron", "केसर"), "Kesar (saffron)"),
    (("cream", "malai", "मलाई"), "Malai (cream)"),
    (("ghee", "घी"), "Ghee"),
    (("onion", "onions", "pyaaz", "pyaz", "प्याज़", "प्याज"), "Pyaaz (onion)"),
    (("tomato", "tomatoes", "tamatar", "टमाटर"), "Tamatar (tomato)"),
    (("capsicum", "bell pepper", "shimla mirch", "शिमला मिर्च"), "Shimla mirch (bell pepper)"),
    (("ginger", "adrak", "अदरक"), "Adrak (ginger)"),
    (("garlic", "lehsun", "लहसुन"), "Lehsun (garlic)"),
    (("doodh", "milk", "दूध"), "Doodh (milk)"),
    (("cheeni", "sugar", "चीनी"), "Cheeni (sugar)"),
    (("mishri", "मिश्री"), "Mishri (rock sugar)"),
    (("paneer", "पनीर"), "Paneer"),
    (("khoya", "mawa", "खोया", "मावा"), "Khoya / Mawa"),
    (("beetroot", "beet", "chukandar", "चुकंदर", "चुकन्दर"), "Chukandar (beetroot)"),
    (("elaichi", "cardamom", "इलायची", "इलाइची"), "Elaichi (cardamom)"),
    (("kaju", "cashew", "cashews", "काजू"), "Kaju (cashews)"),
    (("badam", "almond", "almonds", "बादाम"), "Badam (almonds)"),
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
    "cut",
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
    "ubaal",
    "pees",
    "bhun",
    "लेकर",
    "धोकर",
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
    if not has_seen_cooking and (
        lower.startswith(("ना तो ", "न तो ", "na toh ", "na to "))
        or re.search(r"सीक्रेट|सिक्रेट|secret", lower)
    ):
        return "intro"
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
) -> tuple[str, str, str | None, list[Uncertainty]]:
    """Determine (display_qty, quantity_kind, quantity_text, uncertainties) for a sentence."""
    parsed = parse_explicit_quantities(text)
    if parsed:
        chosen = parsed[0]
        uncertainties = (
            [Uncertainty(term="lagbhag", evidence=chosen.text, confidence="low")]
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
        return chosen_v.spoken, "vague", chosen_v.spoken, uncertainties

    return "not stated", "unspecified", None, []


def _adjacent_amount(segments: list[Segment], idx: int) -> Segment | None:
    """Only attach an isolated measurement with one possible neighboring ingredient."""
    if idx + 1 >= len(segments):
        return None
    current, following = segments[idx : idx + 2]
    if following.start - current.end > 2 or len(ingredient_labels(current.text)) != 1:
        return None
    amount = following.text.strip(" .,!?।")
    parsed = parse_explicit_quantities(amount)
    if len(parsed) != 1 or parsed[0].text != amount:
        return None
    if (
        idx + 2 < len(segments)
        and segments[idx + 2].start - following.end <= 2
        and ingredient_labels(segments[idx + 2].text)
    ):
        return None
    return following


def ingredient_vocabulary(labels: list[str]) -> set[str]:
    """Words for the same ingredients in all supported languages."""
    return {
        word
        for aliases, label in _INGREDIENT_ALIASES
        if label in labels
        for alias in aliases
        for word in alias.split()
    }


def ingredient_labels(text: str) -> list[str]:
    """Match transcript and visual ingredient vocabulary across supported languages."""
    lower = text.lower()
    return [
        label
        for aliases, label in _INGREDIENT_ALIASES
        if any(_contains_alias(lower, a) for a in aliases)
    ]


def _build_ingredient(
    label: str,
    clause: str,
    segments: list[Segment],
    idx: int,
) -> Ingredient:
    seg = segments[idx]
    span_label = f"s{idx}:{seg.start:.1f}-{seg.end:.1f}s"
    qty, kind, qty_text, uncertainties = _bind_quantity_in_sentence(clause)
    if kind == "unspecified":
        adj = _adjacent_amount(segments, idx)
        if adj is not None:
            qty, kind, qty_text, uncertainties = _bind_quantity_in_sentence(adj.text)
            span_label = f"s{idx}-s{idx + 1}:{seg.start:.1f}-{adj.end:.1f}s"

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


def _possible_ingredient(clause: str) -> Ingredient | None:
    """Suggest one near-match after a measure, never silently correct the transcript."""
    amounts = parse_explicit_quantities(clause)
    if len(amounts) != 1:
        return None
    amount = amounts[0]
    tokens = clause[amount.end :].strip().split()[:3]
    candidates = {
        (label, token)
        for aliases, label in _INGREDIENT_ALIASES
        for alias in aliases
        for token in tokens
        if len(alias) >= 3
        and not alias.isascii()
        and len(token) == len(alias)
        and sum(a != b for a, b in zip(alias, token, strict=True)) == 1
    }
    if len(candidates) != 1:
        return None
    label, token = candidates.pop()
    return Ingredient(
        item=f"Possible {label}",
        qty=amount.text,
        quantity_text=amount.text,
        quantity_kind=amount.kind,
        note=f"Check the transcript word “{token}”.",
        uncertainties=[Uncertainty(term="unclear ingredient", evidence=clause)],
    )


def extract_ingredients(segments: list[Segment]) -> list[Ingredient]:
    """Extract ingredients bound to the nearest quantity in the same or adjacent sentence."""
    found: dict[str, Ingredient] = {}
    possible: dict[str, Ingredient] = {}
    for idx, seg in enumerate(segments):
        clauses = re.split(
            r"[,;?!।]+|(?<!\d)\.|\.(?!\d)|\band\b|\baur\b|और", seg.text, flags=re.IGNORECASE
        )
        for clause in clauses:
            labels = ingredient_labels(clause)
            if not labels and (suggestion := _possible_ingredient(clause)):
                possible[suggestion.item.removeprefix("Possible ")] = suggestion
            for label in labels:
                if label in found and found[label].quantity_kind != "unspecified":
                    continue
                candidate = (
                    _build_ingredient(label, clause, segments, idx)
                    if len(labels) == 1
                    else Ingredient(item=label, qty="not stated")
                )
                if label not in found or candidate.quantity_kind != "unspecified":
                    found[label] = candidate

    return _merge_suggestions(found, possible)


def _merge_suggestions(
    found: dict[str, Ingredient], possible: dict[str, Ingredient]
) -> list[Ingredient]:
    for label, suggestion in possible.items():
        if label not in found:
            found[label] = suggestion
        elif found[label].quantity_kind == "unspecified":
            found[label].note = f"Possible amount: {suggestion.qty}. {suggestion.note}"
            found[label].uncertainties.extend(suggestion.uncertainties)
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


def _instruction(text: str) -> str:
    """Simplify direct Hindi instructions without adding actions or quantities."""
    cleaned = re.sub(r"^(?:अब |फिर |तो )+", "", text.strip())
    cleaned = re.sub(r"^(.+?) लेकर$", r"\1 लें।", cleaned)
    return re.sub(r"(डाल|मिला|पका|भून|मैश कर) (?:दो|लेंगे|लीजिए|लेना है)[।.]?$", r"\1 लें।", cleaned)


def extract_tools(segments: list[Segment]) -> list[str]:
    """Extract cooking tools mentioned in the transcript (Roman or Devanagari)."""
    full_text = " ".join(s.text.lower() for s in segments)
    tools = [
        label
        for aliases, label in _TOOL_ALIASES
        if any(_contains_alias(full_text, a) for a in aliases)
    ]
    return tools


def corroborate_ingredients(recipe: Recipe, events: list[VisualEvent]) -> None:
    """Treat frame labels as suggestions, never measurements."""
    seen: dict[str, set[float]] = {}
    for e in events:
        if e.confidence > 0:
            for label in ingredient_labels(" ".join(e.ingredients_seen)):
                seen.setdefault(label, set()).add(e.timestamp)
    for item in recipe.ingredients:
        labels = ingredient_labels(item.item)
        if len(labels) != 1:
            continue
        times = seen.pop(labels[0], set())
        if times:
            item.note = " ".join(filter(None, [item.note, f"Also detected at {min(times):.1f}s."]))
    for label, times in seen.items():
        if len(times) >= 2:
            evidence = f"Visual detections at {min(times):.1f}s and {max(times):.1f}s."
            recipe.ingredients.append(
                Ingredient(
                    item="Possible " + label,
                    qty="not stated",
                    note="Verify in video. " + evidence,
                    uncertainties=[Uncertainty(term="unclear ingredient", evidence=evidence)],
                )
            )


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
                        instruction=_instruction(seg.text) or seg.text,
                        spoken=seg.text,
                        start=seg.start,
                        end=seg.end,
                        cues=list(
                            dict.fromkeys(
                                extract_sensory_cues(seg.text)
                                + [
                                    cue
                                    for event in events
                                    if event.confidence > 0
                                    and seg.start <= event.timestamp < seg.end
                                    for cue in event.cues
                                ]
                            )
                        ),
                        uncertainties=_to_uncertainties(seg.text),
                    )
                )

            notes = ["Generated with local rule-based agent; vague quantities preserved."]
            if intro:
                notes.append(f"Intro omitted from steps ({len(intro)} sentence(s)).")
            if providers.get("vision") in {"local", "local (stub)"} and not any(
                e.confidence for e in events
            ):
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
