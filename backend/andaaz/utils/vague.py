"""Single source of truth for detecting vague Hinglish/English/Devanagari quantities.

Why: Andaaz Se intentionally preserves Dadi's qualitative measurements ("thoda sa",
"andaza se") instead of fabricating gram/ml numbers. Centralizing normalized matching
here guarantees every schema validator, auto-repair pass, and test enforces the same rules.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

# Ordered longest-first so multi-word phrases are matched before their base words.
# Contains ONLY genuine spelling/inflection variants — never clip-specific ASR garbage.
VAGUE_PATTERNS: tuple[tuple[str, str], ...] = (
    # Multi-word phrases
    ("aankh se dekh ke", "aankh se dekh ke"),
    ("ankh se dekh ke", "aankh se dekh ke"),
    ("आँख से देख के", "aankh se dekh ke"),
    ("आंख से देख के", "aankh se dekh ke"),
    ("jitna chahiye", "jitna chahiye"),
    ("जितना चाहिए", "jitna chahiye"),
    ("swad anusar", "swad anusar"),
    ("swaad anusar", "swad anusar"),
    ("स्वाद अनुसार", "swad anusar"),
    ("स्वादानुसार", "swad anusar"),
    ("as needed", "as needed"),
    ("chutki bhar", "chutki"),
    ("चुटकी भर", "chutki"),
    ("thoda sa", "thoda"),
    ("thodha sa", "thoda"),
    ("थोड़ा सा", "thoda"),
    ("थोडा सा", "thoda"),
    ("थोड़े से", "thoda"),
    ("थोड़ी सी", "thoda"),
    ("andaza se", "andaza"),
    ("andaja se", "andaza"),
    ("andaaz se", "andaza"),
    ("अंदाज़ा से", "andaza"),
    ("अंदाज़े से", "andaza"),
    ("अंदाजा से", "andaza"),
    # Single-word variants
    ("thoda", "thoda"),
    ("thodha", "thoda"),
    ("थोड़ा", "thoda"),
    ("थोडा", "thoda"),
    ("थोड़े", "thoda"),
    ("थोड़ी", "thoda"),
    ("andaza", "andaza"),
    ("andaja", "andaza"),
    ("andaaz", "andaza"),
    ("अंदाज़ा", "andaza"),
    ("अंदाज़े", "andaza"),
    ("अंदाजा", "andaza"),
    ("lagbhag", "lagbhag"),
    ("लगभग", "lagbhag"),
    ("kuchh", "kuch"),
    ("kuch", "kuch"),
    ("कुछ", "kuch"),
    ("chutki", "chutki"),
    ("चुटकी", "chutki"),
)

_FUZZY_TARGETS: tuple[tuple[str, str], ...] = (
    ("thoda", "thoda"),
    ("andaza", "andaza"),
    ("chutki", "chutki"),
    ("lagbhag", "lagbhag"),
    ("थोड़ा", "thoda"),
    ("थोड़े", "thoda"),
    ("थोड़ी", "thoda"),
    ("अंदाज़ा", "andaza"),
    ("अंदाजा", "andaza"),
    ("चुटकी", "chutki"),
    ("लगभग", "lagbhag"),
)
_FUZZY_MIN_LEN = 4
_FUZZY_MIN_RATIO = 0.72
_PUNCT_RE = re.compile(r"[^\w\s\u0900-\u097F]", flags=re.UNICODE)
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class VagueMatch:
    """A detected vague quantity term and whether it came from fuzzy matching."""

    term: str
    fuzzy: bool = False
    spoken: str = field(default="", compare=False)


def normalize_text(text: str) -> str:
    """Lowercase, strip punctuation, and normalize whitespace while preserving Devanagari."""
    normalized = unicodedata.normalize("NFC", text).lower()
    normalized = _PUNCT_RE.sub(" ", normalized)
    return _WS_RE.sub(" ", normalized).strip()


def _is_same_script(a: str, b: str) -> bool:
    return a.isascii() == b.isascii()


def _fuzzy_match_token(token: str) -> str | None:
    if len(token) < _FUZZY_MIN_LEN:
        return None
    best_canonical: str | None = None
    best_ratio = 0.0
    for target, canonical in _FUZZY_TARGETS:
        if not _is_same_script(token, target) or token[0] != target[0]:
            continue
        ratio = difflib.SequenceMatcher(None, token, target).ratio()
        if ratio >= _FUZZY_MIN_RATIO and ratio > best_ratio:
            best_ratio = ratio
            best_canonical = canonical
    return best_canonical


def _overlaps_any(span_start: int, span_end: int, occupied: list[tuple[int, int]]) -> bool:
    return any(s <= span_start < e or s < span_end <= e for s, e in occupied)


def _collect_fuzzy_matches(
    norm: str,
    occupied_spans: list[tuple[int, int]],
) -> list[tuple[int, VagueMatch]]:
    found: list[tuple[int, VagueMatch]] = []
    offset = 1
    for token in norm.strip().split(" "):
        span_start, span_end = offset, offset + len(token)
        offset = span_end + 1
        if _overlaps_any(span_start, span_end, occupied_spans):
            continue
        canonical_opt = _fuzzy_match_token(token)
        if canonical_opt is not None:
            occupied_spans.append((span_start, span_end))
            found.append((span_start, VagueMatch(term=canonical_opt, fuzzy=True, spoken=token)))
    return found


def find_vague_matches(text: str) -> list[VagueMatch]:
    """Return deduplicated vague matches with fuzzy flag, in order of appearance."""
    if not text or not text.strip():
        return []

    norm = f" {normalize_text(text)} "
    matches: list[tuple[int, VagueMatch]] = []
    occupied_spans: list[tuple[int, int]] = []

    for variant, canonical in VAGUE_PATTERNS:
        needle = f" {normalize_text(variant)} "
        start = 0
        while True:
            idx = norm.find(needle, start)
            if idx == -1:
                break
            span_start, span_end = idx + 1, idx + len(needle) - 1
            if not _overlaps_any(span_start, span_end, occupied_spans):
                occupied_spans.append((span_start, span_end))
                matches.append((span_start, VagueMatch(term=canonical, spoken=variant)))
            start = idx + 1

    # Check remaining tokens for conservative fuzzy matches (e.g. ASR typos like "लगबबक").
    matches.extend(_collect_fuzzy_matches(norm, occupied_spans))

    matches.sort(key=lambda item: item[0])
    seen: set[str] = set()
    ordered: list[VagueMatch] = []
    words = list(re.finditer(r"[\w\u0900-\u097F]+", text)) if matches else []
    for offset, match in matches:
        if match.term not in seen:
            seen.add(match.term)
            # Map normalized token offsets back to the original spelling and punctuation.
            start = norm[:offset].count(" ") - 1
            end = start + len(match.spoken.split()) - 1
            raw = (
                text[words[start].start() : words[end].end()]
                if 0 <= start <= end < len(words)
                else match.term
            )
            ordered.append(VagueMatch(match.term, match.fuzzy, raw))
    return ordered


def find_vague_terms(text: str) -> list[str]:
    """Return deduplicated canonical vague quantity terms found in text, in order of appearance."""
    return [match.term for match in find_vague_matches(text)]


def has_vague_terms(text: str) -> bool:
    """Return True if text contains any recognized vague quantity term."""
    return bool(find_vague_terms(text))
