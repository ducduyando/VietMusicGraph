"""Plot aggregate results of the evidence verification experiments."""

from argparse import ArgumentParser
import csv
import json
from pathlib import Path
from textwrap import wrap

import export_research_figures as plotting


def read(directory, filename):
    path = directory / filename
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def reasoning_architecture():
    labels = (
        "Vietnamese question",
        "Constrained SLM plan",
        "Resolve IDs and validate intent",
        "Bounded graph traversal",
        "Display answer or abstention",
        "Validate facts, citations and counts",
        "SLM answer schema",
        "Graph, text and network evidence",
    )
    positions = [(x + 0.1, y) for y, xs in ((2.3, range(4)), (0.45, reversed(range(4)))) for x in xs]
    fig, ax = plotting.plt.subplots(figsize=(10, 4), layout="constrained")
    ax.set(xlim=(0, 4), ylim=(0, 3.35))
    ax.axis("off")
    for label, (x, y) in zip(labels, positions, strict=True):
        box = plotting.FancyBboxPatch(
            (x, y),
            0.8,
            0.58,
            boxstyle="round,pad=.03,rounding_size=.05",
            facecolor="#edf5f8",
            edgecolor=plotting.BLUE,
            zorder=3,
        )
        ax.add_patch(box)
        wrapped = "\n".join(wrap(label, 19))
        ax.text(x + 0.4, y + 0.29, wrapped, ha="center", va="center", fontsize=9, zorder=4)
    rows = []
    for index, (left, right) in enumerate(zip(positions, positions[1:], strict=False)):
        x, y = left
        next_x, next_y = right
        if x == next_x:
            start, end = (x + 0.4, y), (next_x + 0.4, next_y + 0.58)
        elif x < next_x:
            start, end = (x + 0.8, y + 0.29), (next_x, next_y + 0.29)
        else:
            start, end = (x, y + 0.29), (next_x + 0.8, next_y + 0.29)
        ax.annotate("", end, start, arrowprops={"arrowstyle": "->", "color": plotting.TEAL, "lw": 1.5})
        rows.append({"source": labels[index], "target": labels[index + 1]})
    ax.text(
        2.0,
        1.58,
        "Deterministic routing for invalid plans. Deterministic answers when generation fails validation.",
        ha="center",
        va="center",
        fontsize=10,
        color=plotting.INK,
    )
    plotting.save("grounded_graphrag_architecture", fig, ("source", "target"), rows)


def language_comparison(directory):
    rows = read(directory, "language_challenge_comparison.csv")
    paired = [row for row in rows if row["category"] not in {"ambiguous_name", "unsupported"}]
    if paired:
        plotting.bars(
            "language_challenge_exact_match",
            [f"{row['category'].replace('_', ' ')} · {row['variant']} (n={row['n']})" for row in paired],
            [float(row["exact_match"]) for row in paired],
            xlabel="Exact match on frozen references and rewritten questions",
            limit=1.1,
        )
    model = read(directory, "model_language_challenge_comparison.csv")
    paired_model = [row for row in model if row["category"] not in {"ambiguous_name", "unsupported"}]
    if paired_model:
        variants = {
            "original": "Original · deterministic",
            "challenge": "Rewritten · deterministic",
            "model_planner": "Rewritten · model planner with fallback",
        }
        labels, scores = [], []
        for variant, label in variants.items():
            group = [row for row in paired_model if row["variant"] == variant]
            count = sum(int(row["n"]) for row in group)
            labels.append(f"{label} (n={count})")
            scores.append(sum(float(row["exact_match"]) * int(row["n"]) for row in group) / count)
        plotting.bars(
            "language_planner_exact_match",
            labels,
            scores,
            xlabel="Exact match on answerable questions",
            limit=1.05,
        )


def extraction_coverage(directory):
    cohorts = (
        ("Qwen3.5 4B", "extraction_coverage.json"),
        ("Qwen2.5 3B", "throughput_extraction_coverage.json"),
    )
    labels, characters = [], []
    for model, filename in cohorts:
        path = directory / filename
        if path.is_file():
            summary = json.loads(path.read_text(encoding="utf-8"))
            labels.append(f"{model} · {summary['model_valid_windows']} windows")
            characters.append(summary["model_unique_characters_schema_valid"])
    if characters:
        plotting.bars(
            "extraction_source_coverage",
            labels,
            characters,
            xlabel="Unique source characters in schema-valid windows (distinct configurations)",
        )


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
        "pagerank_projection_agreement": (
            "projection_sensitivity.csv",
            "projection",
            "pagerank_spearman",
            "PageRank Spearman against shared song projection",
        ),
        "community_projection_agreement": (
            "projection_sensitivity.csv",
            "projection",
            "community_ari",
            "Community ARI against shared song projection",
        ),
        "graphrag_common_subset": (
            "graphrag_method_comparison.csv",
            "method",
            "f1",
            "Macro F1 on the same completed question IDs",
        ),
        "throughput_graphrag_common_subset": (
            "throughput_graphrag_method_comparison.csv",
            "method",
            "f1",
            "Qwen2.5 3B run · Macro F1 on the paired subset",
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
            if "graphrag_method_comparison.csv" in filename:
                labels = [f"{label} (n={row['n']})" for label, row in zip(labels, rows, strict=True)]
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
    language_comparison(directory)
    extraction_coverage(directory)
    reasoning_architecture()


if __name__ == "__main__":
    main()
