"""Render consolidated aggregate artifacts without rerunning experiments."""

import argparse
import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
OUT = REPORTS / "consolidation"
BASE = REPORTS / "research_execution/final_knowledge_graph"
ATLAS = REPORTS / "integration/atlas_credit_correction"
EXTRACTION = REPORTS / "research_execution/extraction_independent/20261216"


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


def quality_figure(output=OUT):
    import matplotlib as mpl

    mpl.use("Agg")
    import matplotlib.pyplot as plt

    base = {r[0]: r for r in rows(BASE / "quality_metrics.csv")[1:]}
    atlas = {r[0]: r for r in rows(output / "quality_metrics.csv")[1:]}
    groups = (
        ("Edge precision, working", base["Edge precision / working"], atlas["working_edges"]),
        ("Edge precision, strict", base["Edge precision / strict"], atlas["strict_edges"]),
        ("Entity accuracy", base["Entity accuracy"], atlas["entities"]),
    )
    mpl.rcParams.update(
        {"font.family": "DejaVu Serif", "font.size": 9, "pdf.fonttype": 42, "svg.fonttype": "none"}
    )
    fig, ax = plt.subplots(figsize=(7.1, 2.85), layout="constrained")
    ax.axvline(90, linestyle="--", linewidth=1, color="#7c807f", label="90% target", zorder=1)
    for i, (_, original, expanded) in enumerate(groups):
        for offset, row, label, color, marker in (
            (-0.14, original, "Knowledge Graph", "#416d85", "o"),
            (0.14, expanded, "Expanded graph", "#b36b42", "s"),
        ):
            value, low, high = (100 * float(x) for x in row[-3:])
            ax.errorbar(
                value,
                i + offset,
                xerr=[[value - low], [high - value]],
                fmt=marker,
                capsize=3,
                color=color,
                label=label if i == 0 else None,
                markersize=5,
            )
            ax.text(102, i + offset, f"{row[2]}/{row[1]}", ha="left", va="center", color=color)
    ax.set_yticks(range(len(groups)), [group[0] for group in groups])
    ax.set(xlim=(68, 111), xlabel="Confirmed share of locked sample (%) · Wilson 95% CI")
    ax.set_xticks((70, 75, 80, 85, 90, 95, 100))
    ax.invert_yaxis()
    ax.set_axisbelow(True)
    ax.grid(axis="x", color="#e5e9ed")
    ax.spines[["right", "top"]].set_visible(False)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncols=3, frameon=False)
    for extension in ("pdf", "svg", "png"):
        file = output / f"quality_comparison.{extension}"
        fig.savefig(file, dpi=300)
        if extension == "svg":
            lines = file.read_text(encoding="utf-8").splitlines()
            file.write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf-8")
    plt.close(fig)


def workbook(output=OUT):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    tabs = {
        "Acceptance": output / "acceptance_matrix.csv",
        "Dataset": OUT / "dataset_statistics.csv",
        "Knowledge Graph quality": BASE / "quality_metrics.csv",
        "Expanded quality": output / "quality_metrics.csv",
        "Independent extraction": EXTRACTION / "test_metrics.csv",
        "Network topology": ATLAS / "full_topology.csv",
        "Degree distribution": ATLAS / "distributions.csv",
        "Small-world": ATLAS / "small_world.csv",
        "Communities": ATLAS / "community_trials.csv",
        "K-core": ATLAS / "coreness.csv",
        "Sensitivity": ATLAS / "sensitivity.csv",
        "GraphRAG and ablation": ATLAS / "qa_historical_comparison.csv",
        "GraphRAG by hop": ATLAS / "model_by_hop.csv",
        "Deterministic by hop": ATLAS / "deterministic_by_hop.csv",
        "Neo4j": output / "neo4j_scope.csv",
    }
    book = Workbook()
    book.remove(book.active)
    for name, path in tabs.items():
        sheet = book.create_sheet(name)
        headers, *data = rows(path)
        sheet.append(headers)
        for row in data:
            cells = []
            for cell in row:
                try:
                    cells.append(int(cell) if cell.lstrip("-").isdigit() else float(cell))
                except ValueError:
                    # Existing CSV values are measured inputs, never spreadsheet formulas.
                    cells.append(cell or None)
            sheet.append(cells)
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
        for column, cells in enumerate(sheet.columns, 1):
            sheet.column_dimensions[get_column_letter(column)].width = min(
                61, max(13, max(len(str(cell.value or "")) for cell in cells) + 2)
            )
            for cell in cells:
                if cell.data_type == "f":
                    cell.data_type = "s"
                cell.font = Font(
                    name="Arial", color="FFFFFF" if cell.row == 1 else "244054", bold=cell.row == 1, size=10
                )
                if cell.row == 1:
                    cell.fill = PatternFill("solid", fgColor="233B50")
    book.save(output / "final_research_tables.xlsx")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("figure", "workbook"))
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    {"figure": quality_figure, "workbook": workbook}[args.format](args.output)
