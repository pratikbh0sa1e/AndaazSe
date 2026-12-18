"""Single source of truth for detecting vague Hinglish/English/Devanagari quantities.

Why: Andaaz Se intentionally preserves Dadi's qualitative measurements ("thoda sa",
"andaza se") instead of fabricating gram/ml numbers. Centralizing normalized matching
here guarantees every schema validator, auto-repair pass, and test enforces the same rules.
"""

from __future__ import annotations

import re
import unicodedata

# Ordered longest-first so multi-word phrases are matched before their base words.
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
    ("तोरे से", "thoda"),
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
    ("लगबबक", "lagbhag"),
    ("kuchh", "kuch"),
    ("kuch", "kuch"),
    ("कुछ", "kuch"),
    ("chutki", "chutki"),
    ("चुटकी", "chutki"),
)

_PUNCT_RE = re.compile(r"[^\w\s\u0900-\u097F]", flags=re.UNICODE)
_WS_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Lowercase, strip punctuation, and normalize whitespace while preserving Devanagari."""
    normalized = unicodedata.normalize("NFC", text).lower()
    normalized = _PUNCT_RE.sub(" ", normalized)
    return _WS_RE.sub(" ", normalized).strip()


def find_vague_terms(text: str) -> list[str]:
    """Return deduplicated canonical vague quantity terms found in text, in order of appearance."""
    if not text or not text.strip():
        return []

    norm = f" {normalize_text(text)} "
    matches: list[tuple[int, str]] = []
    occupied_spans: list[tuple[int, int]] = []

    for variant, canonical in VAGUE_PATTERNS:
        norm_variant = normalize_text(variant)
        needle = f" {norm_variant} "
        start = 0
        while True:
            idx = norm.find(needle, start)
            if idx == -1:
                break
            span_start = idx + 1
            span_end = idx + len(needle) - 1
            if not any(s <= span_start < e or s < span_end <= e for s, e in occupied_spans):
                occupied_spans.append((span_start, span_end))
                matches.append((span_start, canonical))
            start = idx + 1

    matches.sort(key=lambda item: item[0])
    seen: set[str] = set()
    ordered: list[str] = []
    for _, canonical in matches:
        if canonical not in seen:
            seen.add(canonical)
            ordered.append(canonical)
    return ordered


def has_vague_terms(text: str) -> bool:
    """Return True if text contains any recognized vague quantity term."""
    return bool(find_vague_terms(text))
