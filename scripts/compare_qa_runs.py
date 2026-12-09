"""Export aggregate QA comparisons on common scored test questions."""

from argparse import ArgumentParser
import csv
from pathlib import Path

from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.qa_benchmark import ANSWER
from vietmusicgraph.evaluation.qa_metrics import aggregate, paired_bootstrap


def metric(value):
    if value in {"True", "False"}:
        return float(value == "True")
    return float(value) if value else None


def scores(path):
    with (path / "item_metrics.csv").open(encoding="utf-8", newline="") as stream:
        return [
            {**row, **{field: metric(row[field]) for field in ANSWER}}
            for row in csv.DictReader(stream)
            if row["split"] == "test" and row["f1"]
        ]


def compare_snapshots(baseline, enriched, output):
    report = []
    for method in ("M3", "M4", "M5", "M6", "M7"):
        g0 = {row["question_id"]: row for row in baseline if row["method"] == method}
        g2 = {row["question_id"]: row for row in enriched if row["method"] == method}
        common = sorted(g0.keys() & g2.keys())
        if not common:
            raise ValueError(f"No common scored questions for {method}")
        left = [{**g0[key], "method": "G0"} for key in common]
        right = [{**g2[key], "method": "G2"} for key in common]
        paired = paired_bootstrap(left + right, "G2", "G0", "f1", seed=20261209)
        report.append(
            {
                "method": method,
                **{key: value for key, value in paired.items() if key not in {"method", "comparison"}},
                "g0_f1": aggregate(left, ("f1",))["f1"],
                "g2_f1": aggregate(right, ("f1",))["f1"],
            }
        )
    write_table(output, report)


def compare_generation(rows, output):
    methods = tuple(f"M{i}" for i in range(8))
    groups = {
        method: {row["question_id"]: row for row in rows if row["method"] == method} for method in methods
    }
    common = sorted(set.intersection(*(set(group) for group in groups.values())))
    if not common:
        raise ValueError("No questions scored by all generation and deterministic methods")
    write_table(
        output,
        [
            {"method": method, **aggregate([group[key] for key in common], ANSWER)}
            for method, group in groups.items()
        ],
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results"))
    args = parser.parse_args()
    target = args.results / "ablation"
    compare_snapshots(
        scores(args.results / "graphrag"),
        scores(args.results / "graphrag_g2"),
        target / "graph_enrichment_impact.csv",
    )
    compare_generation(scores(args.results / "graphrag_model"), target / "matched_generation_metrics.csv")


if __name__ == "__main__":
    main()
