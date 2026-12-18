"""Tests for vague-term detection across Hinglish, English, and Devanagari."""

from andaaz.utils.vague import find_vague_matches, find_vague_terms, has_vague_terms


def test_hinglish_variants() -> None:
    line = "Ab isme thodha sa ghee aur andaja se sugar daal do, kuchh elaichi bhi."
    assert find_vague_terms(line) == ["thoda", "andaza", "kuch"]


def test_devanagari_and_punctuation() -> None:
    line = "थोड़ा सा घी, अंदाज़ा से दूध, और चुटकी भर इलायची — स्वाद अनुसार!"
    assert find_vague_terms(line) == ["thoda", "andaza", "chutki", "swad anusar"]


def test_english_and_idiomatic_phrases() -> None:
    line = "Add milk as needed, jitna chahiye utna, and aankh se dekh ke pakao."
    assert find_vague_terms(line) == ["as needed", "jitna chahiye", "aankh se dekh ke"]


def test_exact_quantities_not_flagged() -> None:
    assert find_vague_terms("500g grated red carrots and 2 tbsp ghee") == []
    assert not has_vague_terms("250 ml milk")


def test_devanagari_general_variants_and_fuzzy_flag() -> None:
    assert find_vague_terms("थोड़े से काजू और थोड़ी सी इलायची") == ["thoda"]
    assert find_vague_terms("यह लगभग 200 ग्राम है") == ["lagbhag"]
    # Conservative fuzzy match flags 1-char ASR typos without hardcoding clip-specific garbage.
    matches = find_vague_matches("यह लगबग 200 ग्राम है")
    assert len(matches) == 1
    assert matches[0].term == "lagbhag"
    assert matches[0].fuzzy is True
