"""Translate only fully recognized single-ingredient commands, without inference."""

from __future__ import annotations

import re
from typing import Literal

from andaaz.utils.quantities import parse_explicit_quantities

Language = Literal["English", "Hindi", "Hinglish"]

# English, Devanagari, Roman Hindi. A full match prevents dropping modifiers or negations.
_INGREDIENTS = (
    ("carrots", "गाजर", "gajar"),
    ("milk", "दूध", "doodh"),
    ("sugar", "चीनी", "cheeni"),
    ("cashews", "काजू", "kaju"),
    ("almonds", "बादाम", "badam"),
    ("onions", "प्याज", "pyaaz"),
    ("tomatoes", "टमाटर", "tamatar"),
    ("ginger", "अदरक", "adrak"),
    ("garlic", "लहसुन", "lehsun"),
    ("salt", "नमक", "namak"),
    ("water", "पानी", "pani"),
    ("oil", "तेल", "tel"),
    ("ghee", "घी", "ghee"),
    ("paneer", "पनीर", "paneer"),
    ("saffron", "केसर", "kesar"),
    ("cardamom", "इलायची", "elaichi"),
)
_NAMES = {name: forms for forms in _INGREDIENTS for name in forms}
_VERBS = (
    ("add", "डालें", "daalo"),
    ("mix", "मिलाएँ", "milao"),
    ("peel", "छील लें", "chheel lo"),
    ("grind", "पीस लें", "pees lo"),
    ("boil", "उबाल लें", "ubaal lo"),
    ("cut", "काट लें", "kaat lo"),
    ("roast", "भून लें", "bhun lo"),
    ("cook", "पकाएँ", "pakao"),
)
_VERB_LOOKUP = {word: forms for forms in _VERBS for word in forms}
_COMMAND = re.compile(
    r"(?:(?P<verb>" + "|".join(v[0] for v in _VERBS) + r") (?:the )?(?P<object>\S+)"
    r"|(?P<noun>\S+) (?:(?:को|ko) )?(?P<action>.+))"
)


def translate_command(source: str, language: Language) -> str | None:
    """Keep a leading measurement exactly, including its script and units."""
    amounts = parse_explicit_quantities(source)
    if len(amounts) > 1:
        return None
    amount = amounts[0].text if amounts else ""
    command = source.strip().rstrip(".।").lower()
    if amount:
        prefix = source[: amounts[0].start].strip().lower()
        if prefix and prefix not in {v[0] for v in _VERBS}:
            return None
        command = command.replace(amount.lower() + " ", "", 1)
    match = _COMMAND.fullmatch(command)
    if not match:
        return None
    noun = match["object"] or match["noun"]
    verb = match["verb"] or match["action"]
    names, verbs = _NAMES.get(noun), _VERB_LOOKUP.get(verb)
    if not names or not verbs:
        return None
    qty = amount + " " if amount else ""
    if language == "English":
        return f"{verbs[0].capitalize()} {qty or 'the '}{names[0]}."
    if language == "Hindi":
        return f"{qty}{names[1]} {verbs[1]}।"
    subject = qty + names[2] if qty else names[2].capitalize()
    return f"{subject} {verbs[2]}."
