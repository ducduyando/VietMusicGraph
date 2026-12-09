"""Publication figures and the exact plotted data for network analysis runs."""

from collections import Counter
from pathlib import Path

import matplotlib
import networkx as nx
import numpy as np

from vietmusicgraph.analytics.network_metrics import ordered_components
from vietmusicgraph.core.tables import write_table

matplotlib.use("Agg")
from matplotlib import pyplot as plt

COLORS = {"strict": "#0072B2", "working": "#D55E00"}
STYLES = {"strict": "--", "working": "-"}
COMMUNITY_COLORS = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#665191")


def _save(figure, output: Path, name: str, alt: str) -> None:
    figure.savefig(output / f"{name}.png", dpi=300, metadata={"Description": alt})
    figure.savefig(output / f"{name}.svg", metadata={"Date": None, "Description": alt})
    plt.close(figure)


def _distributions(output: Path, tables: dict) -> None:
    series = (
        ("degree_distribution", "degree", "artists", "Degree", "Artists"),
        ("shortest_path_distribution", "distance", "pairs", "Hops in largest component", "Artist pairs"),
        ("community_size_distribution", "size", "count", "Artists per community", "Communities"),
        ("k_core_distribution", "core", "artists", "Core number", "Artists"),
    )
    for name, x, y, x_label, y_label in series:
        rows = tables[name]
        figure, axes = plt.subplots(figsize=(6.75, 3.45), layout="constrained")
        for policy in COLORS:
            group = {row[x]: row[y] for row in rows if row["policy"] == policy}
            xs = range(0 if x in {"core", "degree"} else 1, max(group, default=1) + 1)
            axes.step(
                xs,
                [group.get(key, 0) for key in xs],
                lw=1.85,
                where="mid",
                color=COLORS[policy],
                linestyle=STYLES[policy],
                label=policy.title(),
            )
        axes.legend(frameon=False)
        axes.set(xlabel=x_label, ylabel=y_label, ylim=(0, None))
        write_table(output / f"{name}.csv", rows)
        _save(figure, output, name, f"Strict and working artist network distributions for {x_label.lower()}.")


def _null_panel(output: Path, tables: dict) -> None:
    figure, axes = plt.subplots(ncols=2, figsize=(8.2, 3.9), layout="constrained", sharex=True, sharey=True)
    null_styles = {"erdos_renyi_gnm": ("o", "#0072B2"), "degree_preserving": ("^", "#D55E00")}
    null_rows = tables["random_graph_metrics"]
    observed = [
        {
            "policy": row["policy"],
            "model": "observed",
            "transitivity": row["lcc_transitivity"],
            "mean_path_length": row["mean_path_length"],
        }
        for row in tables["graph_statistics"]
    ]
    for policy, panel in zip(COLORS, axes, strict=True):
        for method, (marker, color) in null_styles.items():
            subset = [
                row
                for row in null_rows
                if row["policy"] == policy and row["model"] == method and row["mean_path_length"] is not None
            ]
            title = "Erdős–Rényi G(n,m)" if method == "erdos_renyi_gnm" else "Degree-preserving swaps"
            panel.scatter(
                [r["transitivity"] for r in subset],
                [r["mean_path_length"] for r in subset],
                marker=marker,
                color=color,
                s=15,
                alpha=0.48,
                label=title,
                linewidths=0,
            )
        actual = next(row for row in observed if row["policy"] == policy)
        if actual["mean_path_length"] is not None:
            panel.scatter(
                actual["transitivity"],
                actual["mean_path_length"],
                c="black",
                marker="D",
                s=38,
                label="Observed",
                zorder=5,
            )
        panel.set(title=policy.title(), xlabel="Transitivity")
    axes[0].set_ylabel("Mean path length in largest component")
    axes[-1].legend(frameon=False, fontsize=8)
    write_table(output / "small_world_nulls.csv", [*null_rows, *observed])
    _save(
        figure,
        output,
        "small_world_nulls",
        "Largest-component transitivity and path length against two null ensembles per policy.",
    )


def _page_rank(output: Path, policies: dict) -> None:
    figure, panels = plt.subplots(ncols=2, figsize=(9, 4.9), layout="constrained", sharex=True)
    rows = []
    for policy, panel in zip(COLORS, panels, strict=True):
        artists = policies[policy]["artists"][:10][::-1]
        labels = [f"{row['rank']}. {row['name']}" for row in artists]
        panel.barh(labels, [row["pagerank"] for row in artists], color=COLORS[policy], alpha=0.88)
        panel.set(title=policy.title(), xlabel="PageRank score", xlim=(0, None))
        rows.extend({"policy": policy, **row} for row in artists)
    write_table(output / "top_pagerank.csv", rows)
    _save(figure, output, "top_pagerank", "Top ten PageRank scores in each policy on a shared scale.")


def _correlations(output: Path, correlation: list[dict]) -> None:
    figure, panels = plt.subplots(ncols=2, figsize=(8.7, 4.25), layout="constrained")
    rows = [row for row in correlation if row["comparison"] == "centrality_metrics"]
    names = list(dict.fromkeys(key for row in rows for key in (row["metric_left"], row["metric_right"])))
    if not names:
        plt.close(figure)
        return
    names_short = {
        "pagerank": "PageRank",
        "degree_centrality": "Degree",
        "weighted_degree": "Strength",
        "betweenness": "Between.",
        "closeness": "Closeness",
        "eigenvector": "Eigenvector",
    }
    color = plt.get_cmap("RdBu").copy()
    color.set_bad("#D9D9D9")
    for policy, panel in zip(COLORS, panels, strict=True):
        matrix = np.full((len(names), len(names)), np.nan)
        for row in rows:
            if row["policy"] == policy and row["spearman"] is not None:
                i, j = names.index(row["metric_left"]), names.index(row["metric_right"])
                matrix[i, j] = matrix[j, i] = row["spearman"]
        image = panel.matshow(matrix, cmap=color, vmin=-1, vmax=1)
        panel.set_title(policy.title(), loc="left", y=1.03)
        marks = [names_short[n] for n in names]
        panel.set_xticks(range(len(names)), marks, rotation=40, ha="right")
        panel.set_yticks(range(len(names)), marks)
        panel.tick_params(labelbottom=True, labeltop=False)
        for i in range(len(names)):
            for j in range(len(names)):
                if np.isfinite(matrix[i, j]):
                    panel.text(
                        j,
                        i,
                        f"{matrix[i, j]:.2f}",
                        ha="center",
                        va="center",
                        fontsize=7,
                        color="white" if abs(matrix[i, j]) > 0.70 else "#1A1A1A",
                    )
    figure.colorbar(image, ax=list(panels), label="Spearman rank correlation", shrink=0.78)
    write_table(output / "ranking_correlations.csv", rows)
    _save(
        figure,
        output,
        "ranking_correlations",
        "Pairwise centrality rank correlations. Diagonal or undefined pairs are gray.",
    )


def _topology(output: Path, graph: nx.Graph, policy: dict, seed: int) -> None:
    components = ordered_components(graph)
    part = graph.subgraph(components[0] if components else set())
    positions = nx.spring_layout(part, seed=seed, weight="weight", iterations=100)
    stats = {row["id"]: row for row in policy["artists"]}
    nodes = [
        {
            "id": node,
            "x": float(positions[node][0]),
            "y": float(positions[node][1]),
            "core": stats[node]["core"],
            "community": stats[node]["community"],
            "degree": stats[node]["degree"],
        }
        for node in part
    ]
    edges = [{"source": a, "target": b, "weight": row["weight"]} for a, b, row in part.edges(data=True)]
    write_table(output / "network_layout_nodes.csv", nodes)
    write_table(output / "network_layout_edges.csv", edges)
    for figure_name, by_community in (
        ("artist_collaboration_graph", False),
        ("community_visualization", True),
    ):
        figure, axes = plt.subplots(figsize=(8, 6), layout="constrained")
        nx.draw_networkx_edges(
            part,
            positions,
            ax=axes,
            edge_color="#526274",
            width=[0.42 + min(row["weight"], 5) * 0.30 for _, _, row in part.edges(data=True)],
            alpha=0.25,
        )
        if by_community:
            for group in sorted({row["community"] for row in nodes}):
                subset = [row["id"] for row in nodes if row["community"] == group]
                nx.draw_networkx_nodes(
                    part,
                    positions,
                    nodelist=subset,
                    ax=axes,
                    node_color=COMMUNITY_COLORS[(group - 1) % 7],
                    node_shape=("o", "s", "^")[((group - 1) // 7) % 3],
                    node_size=[14 + 5 * stats[n]["degree"] for n in subset],
                    edgecolors="white",
                    linewidths=0.35,
                )
                rows = [row for row in nodes if row["community"] == group]
                if len(rows) >= 5:
                    axes.annotate(
                        str(group),
                        (float(np.mean([r["x"] for r in rows])), float(np.mean([r["y"] for r in rows]))),
                        fontsize=7,
                        ha="center",
                        va="center",
                        color="#1A1A1A",
                        bbox={"boxstyle": "circle", "facecolor": "white", "edgecolor": "none", "alpha": 0.78},
                    )
        else:
            nx.draw_networkx_nodes(
                part,
                positions,
                ax=axes,
                node_color="#0072B2",
                node_size=[14 + 5 * stats[n]["degree"] for n in part],
                edgecolors="white",
                linewidths=0.40,
            )
        axes.set_axis_off()
        axes.set_title(
            f"Working network · largest connected component ({len(part)} of {len(graph)})", loc="left"
        )
        _save(
            figure,
            output,
            figure_name,
            f"Seeded undirected network layout for {len(part)} of {len(graph)} artists. Node area tracks degree; edge widths indicate shared songs.",
        )


def _enrichment_comparison(output: Path, rows: list[dict]) -> None:
    if not rows:
        return
    categories = {
        "edges": "Collaboration pairs",
        "lcc_nodes": "Artists in largest component",
        "isolates": "Isolated artists",
        "non_singleton_communities": "Communities with ≥2 artists",
    }
    data = [row for row in rows if row["metric"] in categories]
    figure, panels = plt.subplots(ncols=2, nrows=2, figsize=(8, 5.5), layout="constrained")
    for (key, name), panel in zip(categories.items(), panels.flat, strict=True):
        for index, policy in enumerate(COLORS):
            row = next(r for r in data if r["metric"] == key and r["policy"] == policy)
            panel.bar(
                [index - 0.16, index + 0.16],
                [row["before"], row["after"]],
                color=["white", COLORS[policy]],
                edgecolor=COLORS[policy],
                width=0.30,
            )
        panel.set(title=name, ylim=(0, None))
        panel.set_xticks([0, 1], ["Strict", "Working"])
    panels[0, 0].text(
        0.98,
        0.03,
        "Left: G0 / Right: enriched",
        ha="right",
        va="bottom",
        transform=panels[0, 0].transAxes,
        fontsize=8,
    )
    write_table(output / "enrichment_comparison.csv", data)
    _save(
        figure,
        output,
        "enrichment_comparison",
        "Separate before and after bars for each eligibility policy and count.",
    )


def make_figures(output: Path, graphs: dict, policies: dict, tables: dict, seed: int) -> None:
    output.mkdir(parents=True, exist_ok=True)
    tables["community_size_distribution"] = [
        {"policy": policy, "size": size, "count": count}
        for policy, result in policies.items()
        for size, count in sorted(Counter(row["size"] for row in result["communities"]).items())
    ]
    tables["k_core_distribution"] = [
        {"policy": policy, "core": core, "artists": count}
        for policy, result in policies.items()
        for core, count in sorted(Counter(row["core"] for row in result["artists"]).items())
    ]
    with plt.rc_context(
        {
            "font.family": "DejaVu Sans",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "svg.fonttype": "none",
            "svg.hashsalt": "vmg_network",
        }
    ):
        _distributions(output, tables)
        _null_panel(output, tables)
        _page_rank(output, policies)
        _correlations(output, tables["ranking_correlation"])
        _topology(output, graphs["working"], policies["working"], seed)
        _enrichment_comparison(output, tables.get("enrichment_impact", []))
