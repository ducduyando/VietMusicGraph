"""Verify the frozen graph, corpus and benchmark splits before experiments."""

import json
from pathlib import Path

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.evaluation.corpus_quality import verify_corpus
from vietmusicgraph.knowledge_graph.snapshot import verify_run


def read_jsonl(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def preflight(root, output=None):
    g0_path = root / "data/snapshots/G0"
    corpus_path = root / "data/canonical/corpus"
    bench = root / "data/benchmarks"
    annotations = root / "data/annotations"
    g0, corpus = verify_run(g0_path), verify_corpus(corpus_path)
    active = read_json(root / "data/manifests/baseline_graph_manifest.json")
    if active["id"] != g0["id"] or active["checksums"] != g0["checksums"]:
        raise ValueError("Tracked baseline manifest is out of sync")
    for directory, filename in ((bench, "split_manifest.json"), (annotations, "annotation_manifest.json")):
        for file, expected in read_json(directory / filename)["checksums"].items():
            if Path(file).name != file or sha256(directory / file) != expected:
                raise ValueError(f"Frozen benchmark changed: {file}")
    docs = {row["document_id"]: row for row in read_jsonl(corpus_path / "documents.jsonl")}
    chunks = read_jsonl(corpus_path / "chunks.jsonl")
    dev = set(read_json(bench / "development_document_ids.json"))
    test = set(read_json(bench / "test_document_ids.json"))
    if dev & test or dev | test != docs.keys():
        raise ValueError("Frozen document split is not disjoint and exhaustive")
    for row in chunks:
        text = docs[row["document_id"]]["text"]
        if text[row["start"] : row["end"]] != row["text"]:
            raise ValueError("Corpus chunk offset mismatch")
    sample_counts = {}
    for task in ("ner", "re"):
        samples = read_jsonl(annotations / f"{task}_annotation_candidates.jsonl")
        for sample in samples:
            doc = sample["document_id"]
            split = dev if sample["split"] == "development" else test
            if (
                doc not in split
                or docs[doc]["text"][sample["char_start"] : sample["char_end"]] != sample["text"]
            ):
                raise ValueError("Annotation split or offset invalid")
        sample_counts[task] = len(samples)
    result = {
        "snapshot": g0["id"],
        "manifest_sha256": sha256(g0_path / "manifest.json"),
        "nodes": g0["record_counts"]["nodes"],
        "edges": g0["record_counts"]["relationships"],
        "corpus_sha256": sha256(corpus_path / "manifest.json"),
        "corpus_version": corpus["schema_version"],
        "documents": len(docs),
        "chunks": len(chunks),
        "development_documents": len(dev),
        "test_documents": len(test),
        "annotation_candidates": sample_counts,
    }
    if output:
        atomic_json(output / "input_preflight.json", result)
    return result
