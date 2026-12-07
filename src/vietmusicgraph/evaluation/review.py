"""Deterministic stratified manual precision review with frozen evidence."""

import csv
import hashlib
import json
import random
from collections import defaultdict, deque
from pathlib import Path

from vietmusicgraph.core.io import atomic_json, read_csv, read_json
from vietmusicgraph.knowledge_graph.schema import relationship_id, validate_preview

EVIDENCE_FIELDS = (
    "relation",
    "source",
    "target",
    "source_url",
    "source_record",
    "evidence",
    "validation_status",
)
REVIEW_FIELDS = ("edge_id", *EVIDENCE_FIELDS, "label", "reviewer", "reviewed_at", "notes")


def _digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def create_review(preview: dict, directory: Path, *, seed: int, size: int = 40) -> dict:
    validate_preview(preview)
    if size <= 0:
        raise ValueError("Review size must be positive")
    rng = random.Random(seed)
    buckets = defaultdict(list)
    for row in sorted(preview["edges"], key=relationship_id):
        if row["validation_status"] not in {"catalog_discovery", "rejected", "unresolved"}:
            buckets[row["relation"]].append(row)
    queues = []
    for key in sorted(buckets):
        rng.shuffle(buckets[key])
        queues.append(deque(buckets[key]))
    selected = []
    while queues and len(selected) < size:
        for queue in queues:
            selected.append(queue.popleft())
            if len(selected) == size:
                break
        queues = [queue for queue in queues if queue]
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "manual_review.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, REVIEW_FIELDS)
        writer.writeheader()
        for row in selected:
            writer.writerow({"edge_id": relationship_id(row), **{key: row[key] for key in EVIDENCE_FIELDS}})
    manifest = {
        "run_id": preview["run_id"],
        "requested_size": size,
        "seed": seed,
        "evidence_digests": {relationship_id(row): _digest(row) for row in selected},
        "fixture": bool(
            preview.get("is_fixture") or any(row.get("is_fixture") for row in preview["nodes"] + selected)
        ),
    }
    atomic_json(directory / "review_manifest.json", manifest)
    return manifest


def evaluate_review(preview: dict, directory: Path) -> dict:
    validate_preview(preview)
    manifest = read_json(directory / "review_manifest.json")
    rows = read_csv(directory / "manual_review.csv")
    digests = manifest["evidence_digests"]
    if (
        manifest["run_id"] != preview["run_id"]
        or len(rows) != len(digests)
        or {row["edge_id"] for row in rows} != set(digests)
    ):
        raise ValueError("Review sample has changed or belongs to another run")
    by_id = {relationship_id(row): row for row in preview["edges"]}
    counts = dict.fromkeys(("correct", "incorrect", "uncertain", "unreviewed"), 0)
    for row in rows:
        original = by_id.get(row["edge_id"])
        if (
            not original
            or _digest(original) != digests[row["edge_id"]]
            or any(row[key] != original[key] for key in EVIDENCE_FIELDS)
        ):
            raise ValueError("Review evidence changed")
        label = row["label"].strip()
        if label and (
            label not in ("correct", "incorrect", "uncertain")
            or not all(row[key].strip() for key in ("reviewer", "reviewed_at"))
        ):
            raise ValueError("Review labels require an allowed label, reviewer and date")
        counts[label or "unreviewed"] += 1
    complete = len(rows) == manifest["requested_size"] and counts["unreviewed"] == 0
    precision = counts["correct"] / len(rows) if complete and not manifest["fixture"] else None
    return {
        "sample_size": len(rows),
        **counts,
        "precision": precision,
        "passed": precision is not None and len(rows) == 40 and counts["correct"] >= 37,
    }
