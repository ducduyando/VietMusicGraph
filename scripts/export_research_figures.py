"""Export reviewed aggregate graphics and LaTeX numbers from local research runs."""

from argparse import ArgumentParser
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "paper/figures"
BLUE, TEAL, ORANGE, INK = "#225a86", "#16817e", "#ad5b2c", "#142a3d"


def data(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def table(path):
    with (ROOT / path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def save(name, figure, fields, rows):
    with (DEST / f"{name}.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for extension in ("png", "svg", "pdf"):
        path = DEST / f"{name}.{extension}"
        metadata = (
            {"Date": None}
            if extension == "svg"
            else {"CreationDate": None, "ModDate": None}
            if extension == "pdf"
            else {}
        )
        figure.savefig(path, dpi=300, metadata=metadata, facecolor="white")
        if extension == "svg":
            path.write_text(
                "\n".join(line.rstrip() for line in path.read_text(encoding="utf-8").splitlines()) + "\n",
                encoding="utf-8",
                newline="\n",
            )
    plt.close(figure)


def architecture():
    fig, ax = plt.subplots(figsize=(9.3, 4.1), layout="constrained")
    ax.set(xlim=(0, 10), ylim=(0, 5))
    ax.axis("off")
    nodes = {
        "Source archive": (0.2, 3.4, 2.0, 0.8),
        "G0 snapshot": (2.8, 3.4, 2.0, 0.8),
        "G1 / G2 evidence": (5.4, 3.4, 2.0, 0.8),
        "Network analysis": (8.0, 3.4, 1.8, 0.8),
        "Wikimedia corpus": (0.2, 1.5, 2.0, 0.8),
        "NER / linking / RE": (2.8, 1.5, 2.0, 0.8),
        "Graph and text QA": (5.4, 1.5, 2.0, 0.8),
        "Intelligence UI": (8.0, 1.5, 1.8, 0.8),
    }
    links = [
        ("Source archive", "G0 snapshot"),
        ("G0 snapshot", "G1 / G2 evidence"),
        ("G1 / G2 evidence", "Network analysis"),
        ("Wikimedia corpus", "NER / linking / RE"),
        ("NER / linking / RE", "G1 / G2 evidence"),
        ("Wikimedia corpus", "Graph and text QA"),
        ("G1 / G2 evidence", "Graph and text QA"),
        ("Graph and text QA", "Intelligence UI"),
        ("Network analysis", "Intelligence UI"),
    ]
    for index, (label, (x, y, width, height)) in enumerate(nodes.items()):
        color = BLUE if index < 4 else TEAL
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                width,
                height,
                boxstyle="round,pad=0.04,rounding_size=0.12",
                facecolor="#edf5f8",
                edgecolor=color,
                linewidth=1.25,
                zorder=3,
            )
        )
        ax.text(
            x + width / 2,
            y + height / 2,
            label,
            ha="center",
            va="center",
            color=INK,
            fontsize=10,
            weight="bold",
            zorder=4,
        )
    for start, end in links:
        x, y, w, h = nodes[start]
        a, b, ow, oh = nodes[end]
        if y == b and end != "Graph and text QA":
            origin, target = (x + w + 0.05, y + h / 2), (a - 0.05, b + oh / 2)
        elif start == "Wikimedia corpus":
            origin, target = (x + w / 2, y - 0.04), (a + ow / 2, b - 0.04)
            ax.plot([origin[0], origin[0], target[0]], [origin[1], 0.97, 0.97], color=BLUE, linewidth=1.1)
            origin = (target[0], 0.97)
        elif start == "NER / linking / RE":
            origin, target = (x + w + 0.05, y + h / 2), (a - 0.05, b + oh / 2)
        else:
            origin, target = (x + w / 2, y - 0.06), (a + ow / 2, b + oh + 0.06)
        ax.annotate(
            "", xy=target, xytext=origin, arrowprops={"arrowstyle": "-|>", "color": BLUE, "lw": 1.1}, zorder=2
        )
    save("research_architecture", fig, ("source", "target"), [{"source": a, "target": b} for a, b in links])


def bars(name, labels, values, *, xlabel, color=TEAL, limit=None, annotate=True):
    fig, ax = plt.subplots(figsize=(7.3, 3.8), layout="constrained")
    drawn = ax.barh(labels, values, color=color, height=0.62)
    ax.invert_yaxis()
    maximum = limit or max(values) * 1.25
    ax.set(xlim=(0, maximum), xlabel=xlabel)
    ax.grid(axis="x", color="#e0ebf0")
    ax.set_axisbelow(True)
    if annotate:
        ax.bar_label(drawn, fmt="%.3g", padding=5, color=INK)
    save(
        name,
        fig,
        ("method", "value"),
        [{"method": a, "value": b} for a, b in zip(labels, values, strict=True)],
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    results = parser.parse_args().results.resolve()
    DEST.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "svg.hashsalt": "vietmusicgraph-research",
            "text.color": INK,
            "axes.labelcolor": INK,
        }
    )
    architecture()
    corpus = data("reports/text_corpus/corpus_statistics.json")
    g = data(results / "graph_enrichment/graph_quality_metrics.json")["summary"]
    base = data(results / "network_analysis/g0/analysis_summary.json")["policies"]
    newer = data(results / "network_analysis/g2/analysis_summary.json")["policies"]
    models = table(results / "model_benchmark/model_comparison.csv")
    qa = {
        row["method"]: row
        for row in table(results / "graphrag/overall_metrics.csv")
        if row["split"] == "test"
    }
    rows = {m: float(qa[m]["f1"]) for m in ("M3", "M4", "M5", "M6", "M7")}
    bars(
        "qa_graph_methods",
        list(rows),
        list(rows.values()),
        xlabel="Macro F1 (graph-derived test reference)",
        limit=1.08,
    )
    bars(
        "graph_enrichment_operations",
        ["New candidate edges", "Additional evidence records"],
        [g["operations"]["new_relationship"], g["operations"]["additional_evidence"]],
        xlabel="Count",
    )
    pairs = [values[p]["statistics"]["edges"] for values in (base, newer) for p in ("strict", "working")]
    bars(
        "network_eligibility_comparison",
        ["G0 strict", "G0 working", "G2 strict", "G2 working"],
        pairs,
        xlabel="Undirected artist pairs",
        color=BLUE,
    )
    bars(
        "model_selection_schema_validity",
        [r["model"].split(":")[1].split("-")[0] for r in models],
        [int(r["valid_schema"]) for r in models],
        xlabel="Valid structured responses (30 development trials)",
        limit=34,
    )
    stats = {
        "VMGDocuments": corpus["documents_retained"],
        "VMGChunks": corpus["chunks"],
        "VMGBaseNodes": g["comparison"][0]["nodes"],
        "VMGBaseEdges": g["comparison"][0]["semantic_edges"],
        "VMGEnrichedEdges": g["comparison"][2]["semantic_edges"],
        "VMGNewEdges": g["operations"]["new_relationship"],
        "VMGExtraEvidence": g["operations"]["additional_evidence"],
        "VMGQAItems": qa["M7"]["n"],
        "VMGQAFOne": f"{float(qa['M7']['f1']):.3f}",
        "VMGGraphFOne": f"{float(qa['M4']['f1']):.3f}",
    }
    target = ROOT / "paper/tables/measured_values.tex"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join("\\newcommand{\\" + k + "}{" + str(v) + "}\n" for k, v in stats.items()),
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()
