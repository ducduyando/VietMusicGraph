"""Plot aggregate results of the evidence verification experiments."""

from argparse import ArgumentParser
import csv
from pathlib import Path

import export_research_figures as plotting


def read(directory, filename):
    path = directory / filename
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, default=Path("reports/research_execution/evidence_quality"))
    options = parser.parse_args()
    directory = options.metrics.resolve()
    plotting.DEST = directory / "figures"
    plotting.DEST.mkdir(parents=True, exist_ok=True)
    plots = {
        "model_comparison": (
            "model_comparison.csv",
            "model",
            "entity_matches",
            "Matched positive silver spans",
        ),
        "extraction_protocols": (
            "protocol_comparison.csv",
            "protocol",
            "entity_matches",
            "Matched positive silver spans on development data",
        ),
        "heldout_entities": (
            "heldout_extraction.csv",
            "method",
            "entity_matches",
            "Matched positive silver test spans",
        ),
        "heldout_relations": (
            "heldout_extraction.csv",
            "method",
            "relation_matches",
            "Matched positive silver test relations",
        ),
        "relation_discovery": (
            "relation_candidate_sources.csv",
            "origin",
            "evidence_rows",
            "Source-aligned evidence rows",
        ),
        "collaboration_pairs": (
            "projection_sensitivity.csv",
            "projection",
            "edges",
            "Artist pairs in the working graph",
        ),
        "network_core_sensitivity": (
            "projection_sensitivity.csv",
            "projection",
            "max_core",
            "Largest k-core in the working graph",
        ),
        "graphrag_common_subset": (
            "graphrag_method_comparison.csv",
            "method",
            "f1",
            "Macro F1 on the same completed question IDs",
        ),
        "enrichment_answerability": (
            "enrichment_answerability.csv",
            "snapshot",
            "answerable",
            "Answerable enrichment questions",
        ),
    }
    for name, (filename, group, metric, axis) in plots.items():
        rows = [row for row in read(directory, filename) if row.get(metric)]
        if filename == "projection_sensitivity.csv":
            rows = [row for row in rows if row["policy"] == "working" and row["snapshot"] != "g0"]
        if not rows:
            continue
        values = [float(row[metric]) for row in rows]
        labels = [
            ((row["snapshot"] + " · ") if filename == "projection_sensitivity.csv" else "")
            + row[group].replace("-instruct-q4_K_M", "").replace("_", " ")
            for row in rows
        ]
        plotting.bars(
            name, labels, values, xlabel=axis, limit=1.05 if metric == "f1" else max(values) * 1.25 or 1
        )


if __name__ == "__main__":
    main()
