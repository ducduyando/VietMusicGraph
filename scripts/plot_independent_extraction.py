"""Export the locked extraction benchmark's test figures."""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from vietmusicgraph.core.io import read_json

MODELS = ("production_hybrid", "iter06", "span_025")
DISPLAY = ("Production", "iter06", "Span reranker")
TASKS = ("NER", "EL", "RE_MENTION")
RELATIONS = ("WROTE_EXCLUSIVELY_FOR", "PERFORMED_WITH", "MANAGED_BY", "COACHED_BY")
COLORS = ("#8ba8b6", "#27566d", "#b56538")


def plot(path, output):
    metrics = read_json(path)
    fig, axes = plt.subplots(1, 2, figsize=(10.3, 3.85), layout="constrained")
    specs = [
        (axes[0], TASKS, ("NER", "EL", "RE exact span"), "A  End-to-end micro F1"),
        (
            axes[1],
            RELATIONS,
            ("Exclusive\nwriting", "Performance", "Management", "Coaching"),
            "B  Relation F1",
        ),
    ]
    for axis, keys, labels, heading in specs:
        x = np.arange(len(keys))
        bars = []
        for i, (model, label, color) in enumerate(zip(MODELS, DISPLAY, COLORS, strict=True)):
            series = [
                metrics[model][key]["micro"]
                if key in TASKS
                else metrics[model]["RE_MENTION"]["per_type"][key]
                for key in keys
            ]
            bars.append(
                axis.bar(x + (i - 1) * 0.24, [s["f1"] * 100 for s in series], 0.22, color=color, label=label)
            )
        axis.set(ylim=(0, 107), yticks=(0, 25, 50, 75, 100), ylabel="F1 (%)", xticks=x, xticklabels=labels)
        axis.set_title(heading, loc="left", fontweight="bold")
        axis.set_axisbelow(True)
        axis.grid(axis="y", color="#e1e8eb", linewidth=0.6)
        axis.spines[["top", "right"]].set_visible(False)
        if axis is axes[1]:
            axis.set_xticklabels(
                [
                    f"{label}\n(n={metrics['span_025']['RE_MENTION']['per_type'][key]['support']})"
                    for label, key in zip(labels, keys, strict=True)
                ]
            )
        else:
            for group in bars:
                axis.bar_label(group, fmt="%.1f", padding=2, fontsize=7)
    axes[0].legend(loc="upper right", frameon=False, fontsize=8)
    for extension in ("pdf", "png", "svg"):
        destination = output / f"independent_extraction_test.{extension}"
        fig.savefig(destination, dpi=300, facecolor="white")
        if extension == "svg":
            lines = destination.read_text(encoding="utf8").splitlines()
            destination.write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf8")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metrics", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {"font.family": "DejaVu Sans", "font.size": 9, "pdf.fonttype": 42, "svg.fonttype": "none"}
    )
    plot(args.metrics, args.output)


if __name__ == "__main__":
    main()
