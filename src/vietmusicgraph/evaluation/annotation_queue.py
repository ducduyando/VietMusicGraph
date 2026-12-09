"""Prepare a source-aligned human annotation queue with separate weak suggestions."""

from collections import Counter, defaultdict
from random import Random

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import Dictionary, identifier, rule_relations
from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA
from vietmusicgraph.workflows.research_inputs import read_jsonl


def prepare_annotations(root, output, *, seed, limit=80):
    corpus = root / "data/canonical/corpus"
    graph = read_json(root / "data/snapshots/G0/preview.json")
    dictionary = Dictionary(graph)
    development = set(read_json(root / "data/benchmarks/development_document_ids.json"))
    heldout = set(read_json(root / "data/benchmarks/test_document_ids.json"))
    groups = defaultdict(list)
    marker = set()
    for chunk in read_jsonl(corpus / "chunks.jsonl"):
        doc = chunk["document_id"]
        if doc not in development | heldout:
            continue
        split = "development" if doc in development else "test"
        spans = dictionary.spans(chunk["text"])
        rules = rule_relations(chunk["text"], spans)
        for row in rules:
            start = chunk["start"] + row["start"]
            end = chunk["start"] + row["end"]
            if (doc, start, end) in marker:
                continue
            marker.add((doc, start, end))
            groups[(split, row["predicate"])].append((chunk, row["start"], row["end"], row, spans))
        if not rules:
            left, right = 0, min(400, len(chunk["text"]))
            group = "ambiguous" if any(row["status"] == "ambiguous" for row in spans) else "no_rule_proposal"
            groups[(split, group)].append((chunk, left, right, None, spans))
    rng = Random(seed)
    for pool in groups.values():
        rng.shuffle(pool)
    rows, suggestions = [], []
    while any(groups.values()) and len(rows) < limit:
        for (split, group), pool in sorted(groups.items()):
            if not pool or len(rows) >= limit:
                continue
            chunk, left, right, proposal, spans = pool.pop()
            start, end = chunk["start"] + left, chunk["start"] + right
            key = identifier(chunk["document_id"], start, end)
            rows.append(
                {
                    "sample_id": key,
                    "split": split,
                    "selection_stratum": group,
                    "document_id": chunk["document_id"],
                    "source_url": chunk["source_url"],
                    "start": start,
                    "end": end,
                    "passage": chunk["text"][left:right],
                    "reviewer": "",
                    "review_date": "",
                    "decision": "",
                    "gold_entities": "",
                    "gold_relations": "",
                    "notes": "",
                }
            )
            suggestions.append(
                {
                    "sample_id": key,
                    "label_scope": "unreviewed_suggestions",
                    "relation": {**proposal, "start": start, "end": end} if proposal else None,
                    "spans": [
                        {**m, "start": m["start"] + chunk["start"], "end": m["end"] + chunk["start"]}
                        for m in spans
                        if left <= m["start"] < m["end"] <= right
                    ],
                }
            )
    write_table(output / "review_queue.csv", rows)
    write_table(
        output / "blind_review.csv",
        [{k: v for k, v in row.items() if k != "selection_stratum"} for row in rows],
    )
    jsonl(output / "machine_suggestions.jsonl", suggestions)
    summary = {
        "status": "PASS",
        "reference_type": "unreviewed_review_queue",
        "gold_records": 0,
        "passages": len(rows),
        "split_counts": dict(Counter(r["split"] for r in rows)),
        "strata": dict(Counter(r["selection_stratum"] for r in rows)),
        "seed": seed,
        "corpus_manifest_sha256": sha256(corpus / "manifest.json"),
        "entity_types": list(NODE_TYPES),
        "relations": [r for r in SCHEMA if r != "CATALOG_ASSOCIATION"],
    }
    atomic_json(output / "annotation_manifest.json", summary)
    return summary
