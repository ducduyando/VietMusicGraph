"""Render Section 5 figures from the paper's pinned aggregate research artifacts."""

import csv
from decimal import Decimal
import json
from pathlib import Path
import subprocess

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import StrMethodFormatter

REVISION = "73bb599fe32445259b8eaff8cd0a6387550237c9"
REPORTS = "reports/research_execution/career_relations"
SCORES = f"{REPORTS}/heldout_audit/before_after.csv"
REFERENCE = f"{REPORTS}/heldout_audit/reference_manifest.json"
BASELINE = f"{REPORTS}/expanded/source_comparison.csv"
FINAL_GRAPH = f"{REPORTS}/full_inference/graph_summary.json"
FINAL_SNAPSHOT = "career-relations-full-inference-g2"
TASKS = (("NER", "Named entity recognition"), ("EL", "Entity linking"), ("RE", "Relation extraction"))
PIPELINES = ("before_slm", "separate_slm")
PREDICATES = (
    "WROTE_EXCLUSIVELY_FOR",
    "PERFORMED_WITH",
    "CO_FOUNDED_GROUP_WITH",
    "MEMBER_OF",
    "MANAGED_BY",
    "SIGNED_TO_LABEL",
    "COACHED_BY",
)
OUTCOMES = {
    "unlinked_or_ambiguous": "Unlinked or ambiguous entities",
    "unsupported_semantics": "Unsupported semantics",
    "requires_competition_scope": "Requires competition scope",
    "same_entity": "Same entity at both endpoints",
    "accepted_evidence": "Accepted evidence",
}

NAVY = "#193651"
SLATE = "#536B82"
TEAL = "#26777D"
PALE_BLUE = "#C7D5E2"
RULE = "#DDE6EE"
RUST = "#9A4D30"
PALE_RUST = "#F8ECE5"
SERIF = ["Georgia", "DejaVu Serif"]
STYLE = {
    "font.family": ["Arial", "DejaVu Sans"],
    "font.size": 10,
    "text.color": NAVY,
    "axes.labelcolor": NAVY,
    "xtick.color": SLATE,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "pdf.fonttype": 42,
    "svg.fonttype": "none",
    "svg.hashsalt": "vietmusicgraph-section-5",
}


def committed_text(repo: Path, path: str) -> str:
    """Read the committed blob even when the current checkout is an older revision."""
    return subprocess.check_output(["git", "show", f"{REVISION}:{path}"], cwd=repo, encoding="utf-8")


def mention_f1(rows):
    """Select both SLM arms and keep the unrounded mention-level Micro-F1 values."""
    expected = {(pipeline, task) for pipeline in PIPELINES for task, _ in TASKS}
    scores = {}
    for row in rows:
        key = row["pipeline"], row["task"]
        if key not in expected or (row["matching"], row["averaging"]) != ("mention", "micro"):
            continue
        if key in scores:
            raise ValueError(f"Duplicate mention-level Micro-F1 for {key}")
        value = Decimal(row["f1"])
        if not 0 <= value <= 1:
            raise ValueError(f"Invalid F1 for {key}: {value}")
        scores[key] = value * 100
    if scores.keys() != expected:
        raise ValueError(f"Missing mention-level Micro-F1: {sorted(expected - scores.keys())}")
    return [(scores[PIPELINES[0], task], scores[PIPELINES[1], task]) for task, _ in TASKS]


def graph_counts(baseline_rows, summary):
    """Compare exact G0 and G2 predicate counts, including predicates with no edges."""
    baselines = [
        row for row in baseline_rows if row["configuration"] == "E0" and row["source_increment"] == "G0"
    ]
    if len(baselines) != 1 or summary["snapshot"] != FINAL_SNAPSHOT:
        raise ValueError("Expected the E0/G0 baseline and the official final G2 snapshot")
    graph = summary["graph"]
    by_relation = graph["edges_by_relation"]
    if sum(by_relation.values()) != graph["edges"]:
        raise ValueError("Final G2 predicate counts do not sum to the edge total")
    return [(int(baselines[0][predicate]), by_relation.get(predicate, 0)) for predicate in PREDICATES]


def outcome_counts(summary):
    """Validate the aggregate proposal outcome categories and derive their denominator."""
    tallies = summary["validation"]
    if set(tallies) != OUTCOMES.keys() or any(
        type(count) is not int or count < 0 for count in tallies.values()
    ):
        raise ValueError("Unexpected full-inference validation outcomes")
    total = sum(tallies.values())
    if total <= 0:
        raise ValueError("Validation outcomes must have a positive total")
    return sorted(tallies.items(), key=lambda item: -item[1]), total


def chart(title, subtitle, height, bounds, rows, ticks, xlabel):
    figure = Figure(figsize=(7.2, height))
    FigureCanvasAgg(figure)
    figure.text(0.043, 0.955, title, fontsize=15, fontfamily=SERIF, weight="bold", va="top")
    figure.text(0.044, 0.883, subtitle, fontsize=9.3, color=SLATE, va="top")
    ax = figure.add_axes(bounds, axisbelow=True)
    ax.set(xlim=(0, ticks[-1]), ylim=(-0.52, rows - 0.45), xticks=ticks, yticks=(), xlabel=xlabel)
    ax.tick_params(axis="x", length=0, pad=5, labelsize=8.8)
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="x", color=RULE, linewidth=0.65)
    for spine in ("top", "right", "left"):
        ax.spines[spine].set_visible(False)
    ax.spines["bottom"].set_color(PALE_BLUE)
    ax.axvline(0, color=PALE_BLUE, lw=0.8, zorder=1)
    return figure, ax


def row_text(figure, ax, x, y, value, **style):
    text_y = (
        ax.get_position().y0
        + (y - ax.get_ylim()[0]) / (ax.get_ylim()[1] - ax.get_ylim()[0]) * ax.get_position().height
    )
    figure.text(x, text_y, value, va="center", **style)


def column_header(figure, ax, x, label):
    figure.text(
        x,
        ax.get_position().y1 + 0.018,
        label,
        ha="center",
        va="bottom",
        fontsize=8.6,
        color=SLATE,
        weight="bold",
    )


def paired_markers(ax, before, after, y):
    ax.hlines(y, before, after, color=PALE_BLUE, lw=2.0, zorder=2)
    ax.plot(before, y, marker="o", markersize=8.5, mfc="white", mec=SLATE, mew=1.3, clip_on=False, zorder=3)
    ax.plot(after, y, marker="s", markersize=5, mfc=NAVY, mec=NAVY, clip_on=False, zorder=4)


def paired_legend(figure, before, after, x):
    handles = [
        Line2D([], [], marker="o", ms=7, mfc="white", mec=SLATE, mew=1.2, linestyle="none"),
        Line2D([], [], marker="s", ms=5, mfc=NAVY, mec=NAVY, linestyle="none"),
    ]
    figure.legend(
        handles,
        (before, after),
        loc="upper left",
        bbox_to_anchor=(x, 0.812),
        ncols=2,
        frameon=False,
        fontsize=9,
        borderaxespad=0,
        handlelength=1.0,
        columnspacing=1.6,
    )


def heldout_figure(scores, passages):
    figure, ax = chart(
        "Held-out extraction performance",
        f"{passages} selected Wikipedia passages  •  AI-annotated reference",
        2.95,
        (0.275, 0.245, 0.485, 0.45),
        3,
        (0, 25, 50, 75, 100),
        "Mention-level Micro-F1 (%)",
    )
    paired_legend(figure, *PIPELINES, 0.27)
    column_header(figure, ax, 0.88, "CHANGE")
    for index, ((short, label), (before, after)) in enumerate(zip(TASKS, scores, strict=True)):
        y = 2 - index
        row_text(figure, ax, 0.044, y + 0.15, short, fontsize=11, weight="bold")
        row_text(figure, ax, 0.044, y - 0.15, label, fontsize=8.5, color=SLATE)
        paired_markers(ax, float(before), float(after), y)
        ax.annotate(
            f"{before:.2f}",
            (float(before), y),
            (0, -8),
            textcoords="offset points",
            ha="center",
            va="top",
            fontsize=9,
            color=SLATE,
        )
        ax.annotate(
            f"{after:.2f}",
            (float(after), y),
            (0, 8),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=9,
            weight="bold",
        )
        row_text(
            figure,
            ax,
            0.88,
            y,
            f"{after - before:+.2f} pp",
            ha="center",
            color=RUST,
            weight="bold",
            fontsize=10.5,
        )
    figure.text(
        0.044, 0.055, "pp = percentage points. Changes use unrounded scores.", fontsize=8.2, color=SLATE
    )
    return figure


def enrichment_figure(counts):
    figure, ax = chart(
        "Target relationships in G0 and G2",
        "Exact edge counts for the seven career predicates",
        3.95,
        (0.41, 0.152, 0.36, 0.563),
        7,
        (0, 25, 50, 75, 100, 125, 150),
        "Relationship edges",
    )
    paired_legend(figure, "G0 baseline", "Final G2", 0.405)
    column_header(figure, ax, 0.847, "G0")
    column_header(figure, ax, 0.934, "G2")
    details = {"MANAGED_BY": "Artist management", "SIGNED_TO_LABEL": "Record-label affiliation"}
    for index, (predicate, (before, after)) in enumerate(zip(PREDICATES, counts, strict=True)):
        y = 6 - index
        label = details.get(predicate)
        row_text(
            figure,
            ax,
            0.044,
            y + (0.16 if label else 0),
            predicate,
            fontfamily=["Consolas", "DejaVu Sans Mono"],
            fontsize=9.1,
            weight="bold",
        )
        if label:
            row_text(figure, ax, 0.044, y - 0.22, label, color=RUST, fontsize=8.4)
        paired_markers(ax, before, after, y)
        row_text(figure, ax, 0.847, y, f"{before:,}", color=SLATE, ha="center")
        row_text(figure, ax, 0.934, y, f"{after:,}", weight="bold", ha="center")
    return figure


def validation_figure(outcomes, total):
    figure, ax = chart(
        "Relation proposal validation",
        f"{total:,} proposal outcomes in the full-inference G2 summary",
        3.35,
        (0.34, 0.18, 0.427, 0.56),
        5,
        (0, 500, 1000, 1500),
        "Relation proposals",
    )
    column_header(figure, ax, 0.845, "COUNT")
    column_header(figure, ax, 0.941, "SHARE")
    for index, (key, count) in enumerate(outcomes):
        y = 4 - index
        focus = key == "unlinked_or_ambiguous"
        if focus:
            ax.axhspan(y - 0.39, y + 0.39, color=PALE_RUST, lw=0, zorder=0)
        bar = NAVY if focus else TEAL if key == "accepted_evidence" else SLATE
        ax.barh(y, count, height=0.49, color=bar, zorder=2)
        ink = RUST if focus else NAVY
        weight = "bold" if focus else "normal"
        row_text(figure, ax, 0.044, y, OUTCOMES[key], fontsize=9.6, color=ink, weight=weight)
        row_text(figure, ax, 0.845, y, f"{count:,}", color=ink, weight=weight, ha="center")
        row_text(figure, ax, 0.941, y, f"{count / total:.2%}", color=ink, weight=weight, ha="center")
    return figure


def save(figure, output, stem, description, sources):
    provenance = f"{description} Inputs at Git commit {REVISION}: {', '.join(sources)}."
    metadata = {
        "pdf": {"Subject": provenance, "CreationDate": None, "ModDate": None},
        "svg": {"Description": provenance, "Date": None},
        "png": {"Description": provenance},
    }
    for extension, keywords in metadata.items():
        path = output / f"{stem}.{extension}"
        figure.savefig(path, facecolor="white", dpi=600, metadata=keywords)
        if extension == "svg":
            rows = path.read_text(encoding="utf-8").splitlines()
            path.write_text("\n".join(row.rstrip() for row in rows) + "\n", encoding="utf-8", newline="\n")


def export_section5(repo: Path, output: Path) -> None:
    scores = mention_f1(csv.DictReader(committed_text(repo, SCORES).splitlines()))
    reference = json.loads(committed_text(repo, REFERENCE))
    summary = json.loads(committed_text(repo, FINAL_GRAPH))
    counts = graph_counts(csv.DictReader(committed_text(repo, BASELINE).splitlines()), summary)
    outcomes, total = outcome_counts(summary)
    output.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(STYLE):
        save(
            heldout_figure(scores, reference["samples"]),
            output,
            "heldout_performance",
            "Mention-level Micro-F1 for NER, EL and RE before and after separate SLM extraction.",
            (SCORES, REFERENCE),
        )
        save(
            enrichment_figure(counts),
            output,
            "target_relation_growth",
            "Exact G0 and final G2 edge counts by career predicate.",
            (BASELINE, FINAL_GRAPH),
        )
        save(
            validation_figure(outcomes, total),
            output,
            "validation_outcomes",
            "Counts and shares of the five recorded full-inference proposal outcomes.",
            (FINAL_GRAPH,),
        )
