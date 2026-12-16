"""Check the independent benchmark thresholds against the frozen metrics."""

import argparse
import math
from pathlib import Path

from vietmusicgraph.core.io import read_json
from vietmusicgraph.core.tables import write_table

TARGETS = {"NER": 0.80, "EL": 0.90, "RE_MENTION": 0.70}


def decision(results):
    for task, target in TARGETS.items():
        score = results["span_025"][task]["micro"]
        tp, fp, fn = (score[name] for name in ("tp", "fp", "fn"))
        denominator = 2 * tp + fp + fn
        rebuilt = 2 * tp / denominator if denominator else 0
        if not math.isclose(rebuilt, score["f1"], rel_tol=1e-12):
            raise ValueError(f"{task} score disagrees with the test counts")
        yield {"metric": task, "micro_f1": score["f1"], "strict_minimum": target, "passed": rebuilt > target}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metrics", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = list(decision(read_json(args.metrics)))
    write_table(args.output, rows)
    print("All thresholds met" if all(row["passed"] for row in rows) else "Thresholds not met")


if __name__ == "__main__":
    main()
