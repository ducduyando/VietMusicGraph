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
    plotting.plt.rcParams.update(
        {
            "axes.spines.top": False,
            "axes.spines.right": False,
            "svg.hashsalt": "vietmusicgraph-evidence",
            "text.color": plotting.INK,
        }
    )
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
        if filename == "projection_sensitivity.csv":
            snapshots = {"previous_g2": "Earlier G2", "improved_g2": "Verified G2"}
            projections = {
                "shared_song": "count credits",
                "fractional_newman": "fractional weights",
                "without_largest_song_cliques": "exclude top 3 songs",
            }
            labels = [f"{snapshots[row['snapshot']]} · {projections[row['projection']]}" for row in rows]
        else:
            labels = [row[group].replace("-instruct-q4_K_M", "").replace("_", " ") for row in rows]
        plotting.bars(
            name, labels, values, xlabel=axis, limit=1.05 if metric == "f1" else max(values) * 1.25 or 1
        )
    graph = read(directory, "graph_comparison.csv")
    if graph:
        baseline = next(int(row["semantic_edges"]) for row in graph if row["snapshot"] == "G0")
        additions = [int(row["semantic_edges"]) - baseline for row in graph]
        plotting.bars(
            "graph_enrichment_delta",
            [row["snapshot"].replace("_", " ") for row in graph],
            additions,
            xlabel="Semantic edges added relative to frozen G0",
            limit=max(additions) * 1.25 or 1,
        )
    for output, filename, label in (
        ("reasoning_by_hop", "graphrag_metrics_by_hop.csv", "required_hops"),
        ("deterministic_ablation", "ablation_results.csv", "method"),
    ):
        rows = [row for row in read(directory, filename) if row.get("f1")]
        if label == "required_hops":
            rows = [row for row in rows if row["method"] == "deterministic_graph_qa"]
        if rows:
            plotting.bars(
                output,
                [row[label].replace("_", " ") for row in rows],
                [float(row["f1"]) for row in rows],
                xlabel="Macro F1 on the completed common subset",
                limit=1.05,
            )


if __name__ == "__main__":
    main()
