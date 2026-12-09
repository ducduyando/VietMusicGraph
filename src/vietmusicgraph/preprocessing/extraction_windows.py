"""Sentence-aligned windows that preserve offsets into the original document."""

from collections import defaultdict
import re


def extraction_windows(chunk, *, max_chars, overlap):
    if not 0 <= overlap < max_chars // 2:
        raise ValueError("Overlap must be smaller than half the window")
    text = chunk["text"]
    boundaries = [m.end() for m in re.finditer(r"(?<=[.!?])\s+|\n+", text)]
    cursor = 0
    while cursor < len(text):
        stop = min(len(text), cursor + max_chars)
        if stop < len(text):
            options = [pos for pos in boundaries if cursor + max_chars // 2 <= pos <= stop]
            word_end = text.rfind(" ", cursor + max_chars // 2, stop)
            stop = options[-1] if options else word_end + 1 if word_end >= 0 else stop
        yield {**chunk, "text": text[cursor:stop], "start": chunk["start"] + cursor}
        if stop == len(text):
            break
        next_start = stop - overlap
        sentence_starts = [pos for pos in boundaries if next_start <= pos < stop]
        cursor = sentence_starts[0] if sentence_starts else next_start


def covered_intervals(windows):
    intervals = defaultdict(list)
    for row in windows:
        intervals[row["document_id"]].append((row["start"], row["start"] + len(row["text"])))
    merged = {}
    for document, pieces in intervals.items():
        spans = []
        for left, right in sorted(pieces):
            if spans and left <= spans[-1][1]:
                spans[-1] = spans[-1][0], max(spans[-1][1], right)
            else:
                spans.append((left, right))
        merged[document] = spans
    return merged


def covered_characters(windows):
    return sum(right - left for spans in covered_intervals(windows).values() for left, right in spans)


def fully_covered(record, intervals):
    start, length = record["start"], len(record["text"])
    return any(
        left <= start and start + length <= right for left, right in intervals.get(record["document_id"], ())
    )
