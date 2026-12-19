"""Word-level sentence alignment and step-timing validators (Part 10A + Step 1b)."""

from __future__ import annotations

import re

from andaaz.schemas import RecipeStep, Segment, Word

PAUSE_SPLIT_SECONDS = 0.8
MAX_SENTENCE_SECONDS = 10.0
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


def _split_long_word_buffer(buf: list[Word], max_sentence_s: float) -> list[list[Word]]:
    """Recursively split a word buffer exceeding max_sentence_s at its largest inter-word gap."""
    if len(buf) <= 1 or (buf[-1].end - buf[0].start) <= max_sentence_s:
        return [buf] if buf else []
    split_idx = max(
        range(1, len(buf)),
        key=lambda i: buf[i].start - buf[i - 1].end,
    )
    left, right = buf[:split_idx], buf[split_idx:]
    return _split_long_word_buffer(left, max_sentence_s) + _split_long_word_buffer(
        right, max_sentence_s
    )


def _split_segment_words(
    words: list[Word],
    pause_split_s: float,
    max_sentence_s: float,
) -> list[Segment]:
    raw_groups: list[list[Word]] = []
    buf: list[Word] = []
    for word in words:
        if not word.text.strip():
            continue
        if buf and (word.start - buf[-1].end) > pause_split_s:
            raw_groups.append(buf)
            buf = []
        buf.append(word)
        if word.text.rstrip().endswith(tuple(_SENTENCE_END_CHARS)):
            raw_groups.append(buf)
            buf = []
    if buf:
        raw_groups.append(buf)

    sentences: list[Segment] = []
    for group in raw_groups:
        for chunk in _split_long_word_buffer(group, max_sentence_s):
            _emit_sentence(sentences, chunk)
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
    max_sentence_s: float = MAX_SENTENCE_SECONDS,
) -> list[Segment]:
    """Build sentence Segments whose start/end come from their first/last words.

    Always ends a sentence at each parent segment boundary, splits on Devanagari danda (।),
    ?, !, ., and pauses exceeding ``pause_split_s``, and caps length at ``max_sentence_s``
    by splitting at the largest inter-word gap inside the sentence.
    """
    ordered = sorted(segments, key=lambda s: s.start)
    sentences: list[Segment] = []
    for seg in ordered:
        if seg.words:
            seg_words = sorted(seg.words, key=lambda w: w.start)
            for sent in _split_segment_words(seg_words, pause_split_s, max_sentence_s):
                if sentences and sent.start < sentences[-1].end:
                    sent.start = sentences[-1].end
                    sent.end = max(sent.start, sent.end)
                sentences.append(sent)
        else:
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
