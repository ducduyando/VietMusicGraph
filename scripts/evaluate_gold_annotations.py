"""Score exhaustive, signed span and relation labels on a blind review queue."""

from argparse import ArgumentParser
from collections import Counter
import csv
from datetime import date
import json
from pathlib import Path

from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    keyed = {row["sample_id"]: row for row in rows}
    if len(keyed) != len(rows):
        raise ValueError("Duplicate sample IDs")
    return keyed


def labels(row, start, end):
    def span(item):
        left, right = item["start"], item["end"]
        if type(left) is not int or type(right) is not int or not start <= left < right <= end:
            raise ValueError("Annotation span is outside its passage")
        return left, right

    entities = {(span(e), e["type"]) for e in json.loads(row["gold_entities"])}
    if any(kind not in NODE_TYPES for _, kind in entities):
        raise ValueError("Unknown annotation entity type")
    relations = set()
    for relation in json.loads(row["gold_relations"]):
        s, o, evidence = (span(relation[k]) for k in ("subject", "object", "evidence"))
        predicate = relation["predicate"]
        if (
            predicate not in SCHEMA
            or s == o
            or not evidence[0] <= min(s[0], o[0])
            or max(s[1], o[1]) > evidence[1]
        ):
            raise ValueError("Invalid relationship predicate, endpoints or evidence offsets")
        relations.add((s, predicate, o))
    return entities, relations


def evaluate(review, predictions):
    gold, predicted = records(review), records(predictions)
    counts = {"ner": Counter(), "re": Counter()}
    reviewed = 0
    for key, row in gold.items():
        if row.get("decision") != "reviewed":
            continue
        if not row["reviewer"].strip():
            raise ValueError("Reviewed passages need an identified reviewer")
        date.fromisoformat(row["review_date"])
        start, end = int(row["start"]), int(row["end"])
        if len(row["passage"]) != end - start or key not in predicted:
            raise ValueError("Invalid passage bounds or missing predictions on a reviewed passage")
        truth, actual = labels(row, start, end), labels(predicted[key], start, end)
        for name, expected, observed in zip(counts, truth, actual, strict=True):
            counts[name].update(
                tp=len(expected & observed), fp=len(observed - expected), fn=len(expected - observed)
            )
        reviewed += 1
    result = {"reviewed_passages": reviewed, "status": "PASS" if reviewed else "WAITING_FOR_GOLD"}
    if reviewed:
        for name, c in counts.items():
            tp, fp, fn = c["tp"], c["fp"], c["fn"]
            result[name] = {
                **c,
                "precision": tp / (tp + fp) if tp + fp else None,
                "recall": tp / (tp + fn) if tp + fn else None,
                "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
            }
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    atomic_json(
        args.output,
        {
            **evaluate(args.review, args.predictions),
            "review_sha256": sha256(args.review),
            "prediction_sha256": sha256(args.predictions),
        },
    )


if __name__ == "__main__":
    main()
