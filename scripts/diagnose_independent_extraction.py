"""Count the failure modes of the preselected extraction pipeline on its locked test."""

import argparse
from collections import Counter
import json
from pathlib import Path

from extraction_generalization import spans
from run_extraction_improvement import development_split, load_windows, read_rows
from vietmusicgraph.core.io import read_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.music_extraction import key


def diagnose(reference, predictions, development):
    known = {(kind, key(row["text"][a:b])) for row in development.values() for a, b, kind in spans(row)}
    outcomes = Counter()
    relation_errors = Counter()
    for sid, row in reference.items():
        expected = spans(row)
        actual = spans(predictions[sid])
        for a, b, kind in expected:
            seen = "seen" if (kind, key(row["text"][a:b])) in known else "unseen"
            error = (
                "exact"
                if (a, b, kind) in actual
                else "boundary"
                if any(kind == other and a < y and x < b for x, y, other in actual)
                else "missing_or_wrong_type"
            )
            outcomes[kind, seen, error] += 1
        gold_mentions = {
            entity["id"]: (entity["start"], entity["end"], entity["type"])
            for entity in json.loads(row["entities_json"])
        }
        predicted_mentions = {
            entity["id"]: (entity["start"], entity["end"], entity["type"])
            for entity in json.loads(predictions[sid]["entities_json"])
        }

        def triple(rel, mentions):
            kind = rel["type"]
            left, right = mentions[rel["source"]], mentions[rel["target"]]
            if kind == "PERFORMED_WITH":
                left, right = sorted((left, right))
            return kind, left, right

        predicted_edges = {
            triple(rel, predicted_mentions) for rel in json.loads(predictions[sid]["relations_json"])
        }
        for rel in json.loads(row["relations_json"]):
            kind, left, right = triple(rel, gold_mentions)
            error = (
                "exact"
                if (kind, left, right) in predicted_edges
                else "endpoint_missing"
                if left not in actual or right not in actual
                else "classification_or_direction"
            )
            relation_errors[kind, error] += 1
    return (
        [
            {"entity_type": kind, "development_surface": seen, "outcome": outcome, "count": count}
            for (kind, seen, outcome), count in sorted(outcomes.items())
        ],
        [
            {"relation_type": kind, "outcome": outcome, "count": count}
            for (kind, outcome), count in sorted(relation_errors.items())
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dev, _ = development_split(load_windows())
    entities, relations = diagnose(
        read_rows(args.run / "reference.csv"),
        read_json(args.run / "local_predictions.json")["span_025"],
        dev,
    )
    write_table(args.output / "entity_errors.csv", entities)
    write_table(args.output / "relation_errors.csv", relations)


if __name__ == "__main__":
    main()
