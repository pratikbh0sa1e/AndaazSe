"""Tests for Part 10A word-level timing, sentence splitting, and step timing validation."""

from __future__ import annotations

from andaaz.providers.stt_aws import parse_transcribe_items
from andaaz.schemas import RecipeStep, Segment, Word
from andaaz.utils.alignment import build_sentences, validate_step_timings


def test_parse_transcribe_populates_words() -> None:
    payload = {
        "results": {
            "items": [
                {
                    "type": "pronunciation",
                    "start_time": "0.10",
                    "end_time": "0.50",
                    "alternatives": [{"content": "Ghee", "confidence": "0.97"}],
                },
                {"type": "punctuation", "alternatives": [{"content": "।"}]},
            ]
        }
    }
    segs = parse_transcribe_items(payload)
    assert len(segs) == 1
    assert len(segs[0].words) == 1
    assert segs[0].words[0].text == "Ghee।"
    assert segs[0].words[0].start == 0.10
    assert segs[0].words[0].confidence == 0.97


def test_build_sentences_uses_word_boundaries_not_parent_segment() -> None:
    seg = Segment(
        start=0.0,
        end=20.0,
        text="Ghee daalo। Gajar bhuno!",
        words=[
            Word(start=1.0, end=1.4, text="Ghee"),
            Word(start=1.5, end=2.0, text="daalo।"),
            Word(start=3.2, end=3.7, text="Gajar"),
            Word(start=3.8, end=4.5, text="bhuno!"),
        ],
    )
    sentences = build_sentences([seg])
    assert len(sentences) == 2
    assert (sentences[0].start, sentences[0].end) == (1.0, 2.0)
    assert (sentences[1].start, sentences[1].end) == (3.2, 4.5)


def test_validate_step_timings_catches_duplicates_and_overlaps() -> None:
    bad_steps = [
        RecipeStep(step_number=1, instruction="A", start=0.0, end=5.0),
        RecipeStep(step_number=2, instruction="B", start=0.0, end=5.0),
        RecipeStep(step_number=3, instruction="C", start=4.0, end=7.0),
    ]
    violations = validate_step_timings(bad_steps)
    assert any("identical span" in v for v in violations)
    assert any("overlaps" in v for v in violations)


def test_validate_step_timings_clean_ordered_steps() -> None:
    good_steps = [
        RecipeStep(step_number=1, instruction="A", start=0.0, end=4.0),
        RecipeStep(step_number=2, instruction="B", start=4.0, end=9.5),
    ]
    assert validate_step_timings(good_steps) == []
