"""Word-level sentence alignment and step-timing validators (Part 10A)."""

from __future__ import annotations

import re

from andaaz.schemas import RecipeStep, Segment, Word

PAUSE_SPLIT_SECONDS = 0.8
_SENTENCE_END_CHARS = frozenset({"।", "?", "!", "."})
_TEXT_SPLIT_RE = re.compile(r"(?<=[।?!.])\s+")


def _emit_sentence(sentences: list[Segment], buf: list[Word]) -> None:
    if not buf:
        return
    start = buf[0].start
    end = max(start, buf[-1].end)
    if sentences and start < sentences[-1].end:
        start = sentences[-1].end
        end = max(start, end)
    text = " ".join(w.text.strip() for w in buf if w.text.strip()).strip()
    if text:
        sentences.append(Segment(start=start, end=end, text=text, words=list(buf)))


def _split_word_stream(words: list[Word], pause_split_s: float) -> list[Segment]:
    sentences: list[Segment] = []
    buf: list[Word] = []
    for word in words:
        if not word.text.strip():
            continue
        if buf and (word.start - buf[-1].end) > pause_split_s:
            _emit_sentence(sentences, buf)
            buf = []
        buf.append(word)
        if word.text.rstrip().endswith(tuple(_SENTENCE_END_CHARS)):
            _emit_sentence(sentences, buf)
            buf = []
    _emit_sentence(sentences, buf)
    return sentences


def _split_segment_without_words(seg: Segment) -> list[Segment]:
    parts = [p.strip() for p in _TEXT_SPLIT_RE.split(seg.text) if p.strip()]
    if len(parts) <= 1:
        return [seg.model_copy()]
    total_chars = max(1, sum(len(p) for p in parts))
    span = max(0.0, seg.end - seg.start)
    cursor = seg.start
    out: list[Segment] = []
    for idx, part in enumerate(parts):
        share = span * (len(part) / total_chars)
        end = seg.end if idx == len(parts) - 1 else round(cursor + share, 3)
        out.append(Segment(start=round(cursor, 3), end=max(round(cursor, 3), end), text=part))
        cursor = end
    return out


def build_sentences(
    segments: list[Segment],
    pause_split_s: float = PAUSE_SPLIT_SECONDS,
) -> list[Segment]:
    """Build sentence Segments whose start/end come from their first/last words.

    Splits on Devanagari danda (।), ?, !, ., and pauses exceeding ``pause_split_s``.
    Output sentences are ordered, non-decreasing, and non-overlapping.
    """
    ordered = sorted(segments, key=lambda s: s.start)
    all_words = [w for seg in ordered for w in seg.words]
    if all_words:
        all_words.sort(key=lambda w: w.start)
        return _split_word_stream(all_words, pause_split_s=pause_split_s)

    sentences: list[Segment] = []
    for seg in ordered:
        for piece in _split_segment_without_words(seg):
            if sentences and piece.start < sentences[-1].end:
                piece.start = sentences[-1].end
                piece.end = max(piece.start, piece.end)
            sentences.append(piece)
    return sentences


def validate_step_timings(steps: list[RecipeStep]) -> list[str]:
    """Return human-readable timing violations across RecipeSteps."""
    violations: list[str] = []
    prev_start: float | None = None
    prev_end: float | None = None
    seen_spans: dict[tuple[float, float], int] = {}

    for step in steps:
        if step.start is None or step.end is None:
            continue
        if step.end < step.start:
            violations.append(f"Step {step.step_number} end ({step.end}) < start ({step.start})")
        span = (step.start, step.end)
        if span in seen_spans:
            violations.append(
                f"Step {step.step_number} shares identical span {span} with Step {seen_spans[span]}"
            )
        seen_spans[span] = step.step_number
        if prev_start is not None and step.start < prev_start:
            violations.append(f"Step {step.step_number} start ({step.start}) out of order")
        if prev_end is not None and step.start < prev_end:
            violations.append(
                f"Step {step.step_number} start ({step.start}) overlaps previous end ({prev_end})"
            )
        prev_start, prev_end = step.start, step.end
    return violations
