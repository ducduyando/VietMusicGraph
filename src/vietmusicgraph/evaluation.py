"""Manual precision: fixed sample, human fields empty until actual review."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from .graph import read_csv, write_csv
from .metrics import stratified_sample

REVIEW_FIELDS = ["run_id", "edge_id", "relation", "source", "target", "source_url", "source_system", "evidence",
                 "source_record", "context", "is_fixture", "label", "reviewer", "reviewed_at", "notes"]


def edge_digest(edge):
    return hashlib.sha256(json.dumps(asdict(edge), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def create_review(graph, directory, run_id, *, size=40, seed=20261104):
    sample = stratified_sample(graph.edges.values(), size=size, seed=seed)
    rows = []
    for edge in sample:
        row = {key: asdict(edge).get(key, "") for key in REVIEW_FIELDS}
        row.update(run_id=run_id, edge_id=edge.id, label="", reviewer="", reviewed_at="", notes="")
        rows.append(row)
    write_csv(Path(directory) / "manual_review.csv", rows, REVIEW_FIELDS)
    manifest = {"run_id": run_id, "requested_sample_size": size, "sample_size": len(sample), "seed": seed,
                "sampling": "deterministic stratified round-robin by relation",
                "edge_digests": {e.id: edge_digest(e) for e in sample},
                "is_fixture": any(e.is_fixture for e in sample)}
    (Path(directory) / "review_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def evaluate_review(graph, directory):
    directory = Path(directory)
    manifest = json.loads((directory / "review_manifest.json").read_text())
    rows = read_csv(directory / "manual_review.csv")
    expected = manifest["edge_digests"]
    if len(rows) != len(expected) or {r["edge_id"] for r in rows} != set(expected):
        raise ValueError("Review sample changed or duplicated")
    counts = {"correct": 0, "incorrect": 0, "uncertain": 0, "unreviewed": 0}
    for row in rows:
        edge = graph.edges.get(row["edge_id"])
        if not edge or edge_digest(edge) != expected[edge.id] or row["run_id"] != manifest["run_id"]:
            raise ValueError("Source graph changed since sampling")
        original = asdict(edge)
        for key in ["relation", "source", "target", "source_url", "source_system", "evidence", "source_record", "context"]:
            if row[key] != original[key]:
                raise ValueError(f"Review evidence was edited: {key}")
        label = row["label"].strip()
        if label and label not in {"correct", "incorrect", "uncertain"}:
            raise ValueError("Invalid manual review label")
        if label and (not row["reviewer"].strip() or not row["reviewed_at"].strip()):
            raise ValueError("Manual labels require reviewer and reviewed_at")
        counts[label or "unreviewed"] += 1
    full = len(rows) == 40 and counts["unreviewed"] == 0
    passed = full and counts["correct"] >= 37 and not manifest["is_fixture"]
    return {"sample_size": len(rows), **counts, "required_size": 40, "required_correct": 37,
            "precision": counts["correct"] / 40 if full else None,
            "uncertain_counts_as_correct": False, "passed": passed,
            "status": "passed" if passed else "fixture_not_eligible" if manifest["is_fixture"] else
                      "insufficient_edges" if len(rows) < 40 else "pending_manual_review" if not full else "failed"}
