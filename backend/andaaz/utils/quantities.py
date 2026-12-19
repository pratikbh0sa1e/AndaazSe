"""Hinglish/Devanagari quantity parsing and verbatim grounding checks (Part 10C)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from andaaz.logging_conf import get_logger
from andaaz.schemas import Ingredient, QuantityKind

logger = get_logger("utils.quantities")

_APPROX_WORDS = r"(?:lagbhag|approx(?:imately)?|around|about|लगभग)"
_NUMBER_TOKEN = (
    r"(?:[\d\u0966-\u096F]+(?:\.[\d\u0966-\u096F]+)?|"
    r"ek|do|teen|char|paanch|panch|aadha|dedh|dhai|sau|"
    r"एक|दो|तीन|चार|पांच|पाँच|आधा|डेढ़|ढाई|सौ)"
)
_UNIT_TOKEN = (
    r"(?:kilo|kg|gram|grams|gm|gms|g|glass|katori|chamach|chammach|cup|cups|tbsp|tsp|"
    r"ml|litre|liter|l|किलो|ग्राम|गिलास|कटोरी|चम्मच|कप|एमएल|लीटर)"
)

_EXPLICIT_QTY_RE = re.compile(
    rf"(?P<approx>{_APPROX_WORDS}\s+)?(?P<num>(?:{_NUMBER_TOKEN}\s+){{1,3}})"
    rf"(?P<unit>{_UNIT_TOKEN})(?!\w)",
    flags=re.IGNORECASE | re.UNICODE,
)

# "as needed" is allowed ONLY when Dadi actually used one of these equivalent phrases.
AS_NEEDED_PHRASES: tuple[str, ...] = (
    "as needed",
    "jitna chahiye",
    "जितना चाहिए",
    "swad anusar",
    "swaad anusar",
    "स्वाद अनुसार",
    "स्वादानुसार",
)


@dataclass(frozen=True)
class ParsedQuantity:
    """An explicit exact or approximate quantity extracted verbatim from text."""

    text: str
    kind: QuantityKind
    start: int
    end: int


def parse_explicit_quantities(text: str) -> list[ParsedQuantity]:
    """Parse Hinglish/Devanagari/English quantities as spoken without unit conversion."""
    results: list[ParsedQuantity] = []
    for match in _EXPLICIT_QTY_RE.finditer(text):
        span_text = match.group(0).strip()
        kind: QuantityKind = "approximate" if match.group("approx") else "exact"
        results.append(
            ParsedQuantity(
                text=span_text,
                kind=kind,
                start=match.start(),
                end=match.end(),
            )
        )
    return results


def has_as_needed_phrase(text: str) -> bool:
    """Return True only if text contains an explicit 'as needed' equivalent phrase."""
    lower = text.lower()
    return any(phrase in lower for phrase in AS_NEEDED_PHRASES)


def verify_quantity_grounding(ingredient: Ingredient, transcript_span: str) -> Ingredient:
    """Verify quantity_text occurs verbatim in transcript_span; otherwise drop to unspecified."""
    if not ingredient.quantity_text:
        return ingredient
    if ingredient.quantity_text in transcript_span:
        return ingredient

    logger.warning(
        "quantity_ungrounded_dropped",
        extra={
            "extra_data": {
                "item": ingredient.item,
                "quantity_text": ingredient.quantity_text,
                "source_span": ingredient.source_span,
            }
        },
    )
    return ingredient.model_copy(
        update={
            "qty": "not stated",
            "quantity_kind": "unspecified",
            "quantity_text": None,
        }
    )
