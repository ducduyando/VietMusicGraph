"""Render the published, aggregate-only Atlas credit correction tables."""

import argparse
import csv
from pathlib import Path


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def figure(path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    matplotlib.rcParams.update({"font.family": "DejaVu Serif", "font.size": 9, "pdf.fonttype": 42})
    working = {r["graph"]: r for r in read_rows(path / "projection_before_after.csv") if r["policy"] == "working"}
    order = ("official", "atlas_original", "previous_merge", "corrected")
    labels = ("Knowledge Graph", "Original Atlas", "Previous merge", "Corrected candidate")
    colors = ("#597a95", "#597a95", "#bd7846", "#315f72")
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.45), layout="constrained")
    for ax, key, title in zip(axes, ("collaboration_pairs", "isolates"), ("Collaboration pairs", "Isolates"), strict=True):
        counts = [int(working[name][key]) for name in order]
        bars = ax.barh(labels, counts, color=colors, height=0.58)
        ax.bar_label(bars, labels=[f"{count:,}" for count in counts], padding=5)
        ax.invert_yaxis()
        ax.set(xlim=(0, max(counts) * 1.24), title=title)
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#e3e7eb", linewidth=0.65)
        ax.spines[["left", "top", "right"]].set_visible(False)
        ax.tick_params(axis="y", length=0)
    axes[1].tick_params(labelleft=False)
    for extension in ("pdf", "png"):
        fig.savefig(path / f"projection_comparison.{extension}", dpi=300)
    plt.close(fig)

    comparison = path / "qa_historical_comparison.csv"
    if not comparison.is_file():
        return
    by_method = {row["method"]: row for row in read_rows(comparison)}
    keys = ("M6", "deterministic_graph_qa", "without_multi_hop", "without_sna", "without_schema_constraints")
    labels = ("M6", "Deterministic QA", "Without multi-hop", "Without SNA", "Without schema constraints")
    fig, ax = plt.subplots(figsize=(6.4, 2.9), layout="constrained")
    lines = ax.vlines(
        range(len(keys)),
        [100 * float(by_method[key]["candidate_f1"]) for key in keys],
        [100 * float(by_method[key]["official_f1"]) for key in keys],
        color="#b8c4cc",
        linewidth=1.4,
    )
    lines.set_zorder(1)
    for field, title, color, marker in (
        ("official_f1", "Knowledge Graph", "#597a95", "o"),
        ("candidate_f1", "Corrected candidate", "#bd7846", "s"),
    ):
        ax.scatter(range(len(keys)), [100 * float(by_method[key][field]) for key in keys],
                   label=title, c=color, marker=marker, zorder=2)
    ax.set_xticks(range(len(keys)), labels, rotation=13, ha="right")
    ax.set(ylabel="Answer F1 (%)", ylim=(0, 100), title="GraphRAG on 43 historical questions")
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#e3e7eb", linewidth=0.65)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="upper center", ncols=2, frameon=False)
    for extension in ("pdf", "png"):
        fig.savefig(path / f"qa_comparison.{extension}", dpi=300)
    plt.close(fig)


def workbook(path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    tabs = {
        "Projection": "projection_before_after",
        "New artists": "new_artist_connectivity",
        "Credit trace": "credit_trace",
        "Missing pairs": "missing_pair_reasons",
        "Topology": "topology",
        "Full SNA topology": "full_topology",
        "Distribution": "distributions",
        "Small world": "small_world",
        "Network sensitivity": "sensitivity",
        "Community trials": "community_trials",
        "Coreness": "coreness",
        "Deterministic QA": "deterministic_metrics",
        "Deterministic by hop": "deterministic_by_hop",
        "Qwen completion": "model_completion",
        "Qwen matched subset": "model_interim_matched",
        "Qwen and ablations": "model_metrics",
        "Qwen by hop": "model_by_hop",
        "QA historical comparison": "qa_historical_comparison",
    }
    book = Workbook()
    book.remove(book.active)
    for title, stem in tabs.items():
        source = path / f"{stem}.csv"
        if not source.is_file():
            continue
        sheet = book.create_sheet(title)
        with source.open(encoding="utf-8", newline="") as stream:
            rows = csv.reader(stream)
            sheet.append(next(rows))
            for row in rows:
                values = []
                for value in row:
                    try:
                        values.append(int(value) if value.lstrip("-").isdigit() else float(value))
                    except ValueError:
                        values.append(value or None)
                sheet.append(values)
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
        for column, cells in enumerate(sheet.columns, 1):
            sheet.column_dimensions[get_column_letter(column)].width = min(
                46, max(12, max(len(str(cell.value or "")) for cell in cells) + 2)
            )
            for cell in cells:
                header = cell.row == 1
                cell.font = Font(name="Arial", size=10, bold=header, color="FFFFFF" if header else "202A34")
                if header:
                    cell.fill = PatternFill("solid", fgColor="233B50")
    book.save(path / "experiment_results.xlsx")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("figure", "workbook"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    {"figure": figure, "workbook": workbook}[args.format](args.directory)
