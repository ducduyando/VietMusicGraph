"""Lock a document-split NER/EL/RE benchmark before any annotation or scoring.

Development keeps every document that earlier extraction rounds inspected. Validation and test
come only from documents that no earlier development, held-out or test set used. Documents are
assigned to validation or test by a seeded, cue-stratified split; windows are then drawn from
each document without looking at any system output.
"""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import random
import re

from vietmusicgraph.core.io import atomic_json, sha256

SEED = 20261216
CUES = {
    "WROTE_EXCLUSIVELY_FOR": r"viết riêng|sáng tác riêng|dành riêng cho|độc quyền cho|chắp bút riêng",
    "PERFORMED_WITH": (
        r"song ca|hát đôi|biểu diễn cùng|trình diễn cùng|hát cùng|hòa giọng|"
        r"cùng (?:biểu diễn|trình diễn|thể hiện)|kết hợp cùng|đội hình"
    ),
    "MANAGED_BY": r"quản lý|đầu quân|công ty chủ quản|ký hợp đồng|trực thuộc|rời công ty|Entertainment",
    "COACHED_BY": r"huấn luyện viên|đội của|học trò|cố vấn|dìu dắt|người thầy",
}
MAX_CUE_WINDOWS_PER_DOCUMENT = 3
RANDOM_WINDOWS_PER_DOCUMENT = 1
MIN_CHARS = 180


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def cue_profile(text):
    return {name: bool(re.search(pattern, text, re.I)) for name, pattern in CUES.items()}


def build(args):
    windows = [json.loads(line) for line in args.windows.read_text(encoding="utf8").splitlines()]
    by_chunk = {w["chunk_id"]: w for w in windows}
    documents = defaultdict(list)
    for window in windows:
        documents[window["document_id"]].append(window)
    url = {doc: items[0]["source_url"] for doc, items in documents.items()}

    used_documents = {row["document_id"] for row in read_rows(args.development_samples)}
    used_documents |= {
        by_chunk[row["sample_id"]]["document_id"]
        for row in read_rows(args.heldout_reference)
        if row["sample_id"] in by_chunk
    }
    used_urls = set()
    for path in args.previous_test:
        used_urls |= {row["source_url"] for row in read_rows(path)}
    used_documents |= {doc for doc in documents if url[doc] in used_urls}
    free = sorted(set(documents) - used_documents)

    rng = random.Random(SEED)
    profile = {}
    for doc in free:
        counts = Counter()
        for window in documents[doc]:
            counts.update(k for k, hit in cue_profile(window["text"]).items() if hit)
        profile[doc] = counts
    strata = defaultdict(list)
    for doc in free:
        dominant = max(CUES, key=lambda k: (profile[doc][k], k)) if profile[doc] else "NONE"
        strata[dominant].append(doc)
    assignment = {}
    for name in sorted(strata):
        members = strata[name]
        rng.shuffle(members)
        for i, doc in enumerate(members):
            assignment[doc] = "validation" if i % 2 == 0 else "test"

    samples = {"validation": [], "test": []}
    for doc in free:
        ordered = sorted(documents[doc], key=lambda w: w["start"])
        eligible = [w for w in ordered if len(w["text"]) >= MIN_CHARS]
        cue = [w for w in eligible if any(cue_profile(w["text"]).values())]
        rng.shuffle(cue)
        chosen = sorted(cue[:MAX_CUE_WINDOWS_PER_DOCUMENT], key=lambda w: w["start"])
        rest = [
            w
            for w in eligible
            if w not in chosen and w["section_kind"] in {"career", "article", "competition", "lead"}
        ]
        rng.shuffle(rest)
        chosen += rest[:RANDOM_WINDOWS_PER_DOCUMENT]
        for window in chosen:
            samples[assignment[doc]].append(
                {
                    "sample_id": window["chunk_id"],
                    "document_id": doc,
                    "source_url": window["source_url"],
                    "offset_in_document": window["start"],
                    "section_kind": window["section_kind"],
                    "selection": "cue" if window in cue else "random",
                    "cues": sorted(k for k, hit in cue_profile(window["text"]).items() if hit),
                    "text": window["text"],
                }
            )
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = {
        "seed": SEED,
        "windows_sha256": sha256(args.windows),
        "development_documents": sorted(used_documents),
        "split_documents": {
            split: sorted(d for d, s in assignment.items() if s == split) for split in ("validation", "test")
        },
        "cue_patterns": CUES,
        "rules": {
            "max_cue_windows_per_document": MAX_CUE_WINDOWS_PER_DOCUMENT,
            "random_windows_per_document": RANDOM_WINDOWS_PER_DOCUMENT,
            "min_chars": MIN_CHARS,
        },
        "samples": {},
    }
    for split, rows in samples.items():
        path = args.output / f"{split}_windows.jsonl"
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf8")
        manifest["samples"][split] = {
            "count": len(rows),
            "documents": len({r["document_id"] for r in rows}),
            "cue_windows": Counter(c for r in rows for c in r["cues"]),
            "sha256": sha256(path),
        }
    atomic_json(args.output / "split_manifest.json", manifest)
    print(json.dumps(manifest["samples"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--windows", type=Path, required=True)
    parser.add_argument("--development-samples", type=Path, required=True)
    parser.add_argument("--heldout-reference", type=Path, required=True)
    parser.add_argument("--previous-test", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args())
