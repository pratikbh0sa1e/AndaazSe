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


def test_build_sentences_splits_at_segment_boundary_and_max_seconds() -> None:
    # Two segments without punctuation -> must still split at the segment boundary.
    seg1 = Segment(
        start=0.0,
        end=4.0,
        text="ना तो गाजर काटने का झंझट",
        words=[
            Word(start=0.0, end=1.0, text="ना"),
            Word(start=1.1, end=2.0, text="तो"),
            Word(start=2.1, end=3.0, text="गाजर"),
            Word(start=3.1, end=4.0, text="काटने"),
        ],
    )
    seg2 = Segment(
        start=4.1,
        end=8.0,
        text="एक किलो लाल गाजर लो",
        words=[
            Word(start=4.1, end=5.0, text="एक"),
            Word(start=5.1, end=6.0, text="किलो"),
            Word(start=6.1, end=7.0, text="लाल"),
            Word(start=7.1, end=8.0, text="गाजर"),
        ],
    )
    by_seg = build_sentences([seg1, seg2])
    assert len(by_seg) == 2
    assert (by_seg[0].start, by_seg[0].end) == (0.0, 4.0)
    assert (by_seg[1].start, by_seg[1].end) == (4.1, 8.0)

    # Single continuous 16s segment without punctuation -> split at largest inter-word gap.
    continuous = Segment(
        start=0.0,
        end=16.0,
        text="a b c d",
        words=[
            Word(start=0.0, end=4.0, text="a"),
            Word(start=4.1, end=8.0, text="b"),
            Word(start=8.7, end=12.0, text="c"),  # 0.7s gap (largest, <= 0.8s pause threshold)
            Word(start=12.1, end=16.0, text="d"),
        ],
    )
    capped = build_sentences([continuous], max_sentence_s=10.0)
    assert len(capped) == 2
    assert capped[0].text == "a b"
    assert capped[1].text == "c d"
    assert all((s.end - s.start) <= 10.0 for s in capped)
