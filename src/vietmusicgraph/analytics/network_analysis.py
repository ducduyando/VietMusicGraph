"""Execute and record artist network experiments on frozen KG snapshots."""

from collections import Counter, defaultdict
from importlib.metadata import PackageNotFoundError, version
from io import BytesIO
from itertools import combinations
import math
from pathlib import Path
from statistics import fmean

import networkx as nx
from scipy.stats import spearmanr
import yaml

from vietmusicgraph.core.io import atomic_json, atomic_text, file_lock, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run

from .network_metrics import (
    community_trials,
    null_metrics,
    ordered_components,
    summarize_nulls,
    topology_statistics,
)
from .network_projection import POLICIES, network_records, project_artist_network

SCORES = ("pagerank", "degree_centrality", "weighted_degree", "betweenness", "closeness", "eigenvector")


def _load_config(path: Path) -> dict:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("null_realizations", "bootstrap_samples", "degree_swap_attempts_per_edge"):
        if not isinstance(config[key], int) or not 1 <= config[key] <= 10_000:
            raise ValueError(f"Expected a positive bounded integer for {key}")
    if not 0 < config["pagerank_damping"] < 1:
        raise ValueError("PageRank damping must lie between zero and one")
    if not 0 <= config["seed"] < 2**31 or any(not 0 <= seed < 2**31 for seed in config["community_seeds"]):
        raise ValueError("Seeds must fit signed 32-bit random generators")
    if not set(config["community_methods"]) <= {"leiden", "louvain"}:
        raise ValueError("Unsupported community method")
    if any(not math.isfinite(value) or value <= 0 for value in config["community_resolutions"]):
        raise ValueError("Community resolutions must be positive and finite")
    return config


def _scores(graph: nx.Graph, config: dict, primary: dict) -> tuple[list[dict], list[dict]]:
    alpha = config["pagerank_damping"]
    membership = primary["membership"]
    node_order = sorted(graph)
    by_group = defaultdict(set)
    for node, group in membership.items():
        by_group[group].add(node)
    eigenvector = {}
    components = ordered_components(graph)
    if components and len(components[0]) >= 2:
        try:
            eigenvector = nx.eigenvector_centrality(
                graph.subgraph(components[0]), max_iter=2000, tol=1e-10, weight="weight"
            )
        except nx.PowerIterationFailedConvergence:
            pass
    overall = {
        "pagerank": nx.pagerank(graph, alpha=alpha, weight="weight", max_iter=500, tol=1e-10),
        "degree_centrality": nx.degree_centrality(graph),
        "weighted_degree": dict(graph.degree(weight="weight")),
        "betweenness": nx.betweenness_centrality(graph, weight=None),
        "closeness": nx.closeness_centrality(graph),
        "eigenvector": eigenvector,
    }
    core = nx.core_number(graph)
    intra, communities = {}, []
    for group, members in sorted(by_group.items()):
        subgraph = graph.subgraph(members)
        inside_scores = nx.pagerank(subgraph, alpha=alpha, weight="weight", max_iter=500, tol=1e-10)
        for node in members:
            intra[node] = {
                "community_pagerank": inside_scores[node],
                "community_degree": subgraph.degree(node),
                "external_degree": graph.degree(node) - subgraph.degree(node),
                "bridge_communities": len({membership[n] for n in graph[node]} - {group}),
            }
        representatives = sorted(
            members, key=lambda node: (-inside_scores[node], -subgraph.degree(node), node)
        )[:3]
        communities.append(
            {
                "community": group,
                "size": len(members),
                "weight": sum(row["weight"] for _, _, row in subgraph.edges(data=True)),
                "internal_edges": subgraph.number_of_edges(),
                "external_edges": sum(intra[node]["external_degree"] for node in members),
                "density": nx.density(subgraph),
                "representatives": [
                    {"id": node, "name": graph.nodes[node]["name"], "pagerank": inside_scores[node]}
                    for node in representatives
                ],
            }
        )
    artists = [
        {
            "id": node,
            "name": graph.nodes[node]["name"],
            "community": membership[node],
            "core": core[node],
            "degree": graph.degree(node),
            **{key: values.get(node) for key, values in overall.items()},
            **intra[node],
        }
        for node in node_order
    ]
    artists.sort(key=lambda row: (-row["pagerank"], row["id"]))
    for rank, row in enumerate(artists, 1):
        row["rank"] = rank
    return artists, communities


def _spearman(left, right) -> float | None:
    paired = [(a, b) for a, b in zip(left, right, strict=True) if a is not None and b is not None]
    if len(paired) < 2:
        return None
    a, b = zip(*paired, strict=True)
    if len(set(a)) == 1 or len(set(b)) == 1:
        return None
    return float(spearmanr(a, b).statistic)


def _comparisons(label: str, left: list[dict], right: list[dict]) -> tuple[list[dict], list[dict]]:
    previous, current = ({row["id"]: row for row in scope} for scope in (left, right))
    common = sorted(previous.keys() & current.keys())
    ranking = [
        {
            "comparison": label,
            "id": artist,
            "name": current[artist]["name"],
            "left_rank": previous[artist]["rank"],
            "right_rank": current[artist]["rank"],
            "places_gained": previous[artist]["rank"] - current[artist]["rank"],
            "left_pagerank": previous[artist]["pagerank"],
            "right_pagerank": current[artist]["pagerank"],
        }
        for artist in common
    ]
    comparisons = [
        {
            "comparison": label,
            "metric_left": score,
            "metric_right": score,
            "common_artists": len(common),
            "paired_scores": sum(
                previous[node][score] is not None and current[node][score] is not None for node in common
            ),
            "spearman": _spearman(
                (previous[node][score] for node in common), (current[node][score] for node in common)
            ),
            "top10_overlap": len({row["id"] for row in left[:10]} & {row["id"] for row in right[:10]}),
            "top20_overlap": len({row["id"] for row in left[:20]} & {row["id"] for row in right[:20]}),
        }
        for score in SCORES
    ]
    return comparisons, ranking


def _network_exports(directory: Path, graph: nx.Graph, data: dict) -> None:
    policy = data["policy"]
    atomic_json(directory / f"{policy}.json", data)
    write_table(directory / f"{policy}_nodes.csv", data["nodes"], fields=("id", "name"))
    write_table(
        directory / f"{policy}_edges.csv",
        data["edges"],
        fields=(
            "source",
            "target",
            "weight",
            "product_ids",
            "relationship_ids",
            "evidence_ids",
            "relations",
            "supports",
        ),
    )
    graphml = nx.Graph(snapshot_id=data["snapshot_id"], policy=policy)
    graphml.add_nodes_from(graph.nodes(data=True))
    graphml.add_weighted_edges_from((row["source"], row["target"], row["weight"]) for row in data["edges"])
    buffer = BytesIO()
    nx.write_graphml_xml(graphml, buffer)
    atomic_text(directory / f"{policy}.graphml", buffer.getvalue().decode("utf-8"))


def _site(out: Path, value: dict) -> None:
    atomic_json(out / "artist_metrics.json", value)


def _run(preview: dict, out: Path, config: dict, comparison: dict | None) -> dict:
    snapshot = preview["run_id"]
    policies, tables, skipped = {}, defaultdict(list), []
    graphs = {policy: project_artist_network(preview, policy) for policy in POLICIES}
    metadata = {}
    for policy_index, (policy, graph) in enumerate(graphs.items()):
        prefix = {"snapshot_id": snapshot, "policy": policy}
        stats, histogram = topology_statistics(graph)
        records = network_records(graph)
        _network_exports(out / "networks", graph, records)
        number_of_products = len({p for row in records["edges"] for p in row["product_ids"]})
        stats["unique_shared_songs"] = number_of_products
        stats["max_edge_weight"] = max((row["weight"] for row in records["edges"]), default=0)
        seed = config["seed"] + policy_index
        nulls = null_metrics(
            graph, seed, config["null_realizations"], config["degree_swap_attempts_per_edge"]
        )
        null_comparison = summarize_nulls(stats, nulls, seed, config["bootstrap_samples"])
        trials, stability, primary, unavailable = community_trials(graph, config)
        artists, communities = _scores(graph, config, primary)
        stats.update(
            modularity=primary["modularity"],
            community_count=primary["communities"],
            non_singleton_communities=primary["non_singleton_communities"],
            max_core=max((row["core"] for row in artists), default=0),
        )
        status = [{**prefix, **row} for row in unavailable]
        if stats["lcc_nodes"] >= 2 and not any(row["eigenvector"] is not None for row in artists):
            status.append({**prefix, "method": "eigenvector", "reason": "Power iteration did not converge"})
        skipped.extend(status)
        active = [row for row in stability if row["ari_active"] is not None]
        summary_ari = {}
        for method in config["community_methods"]:
            same_setting = [
                row["ari_active"]
                for row in active
                if row["left_method"] == row["right_method"] == method
                and row["left_resolution"]
                == row["right_resolution"]
                == config["primary_community_resolution"]
            ]
            if same_setting:
                summary_ari[method] = fmean(same_setting)
        metadata[policy] = {
            "statistics": stats,
            "null_comparison": null_comparison,
            "ari_active_primary_resolution": summary_ari,
            "community_runs": len(trials),
            "max_core_size": (
                sum(row["core"] == stats["max_core"] for row in artists) if stats["max_core"] else 0
            ),
            "bridge_artists": sum(row["bridge_communities"] > 0 for row in artists),
        }
        policies[policy] = {"statistics": stats, "artists": artists, "communities": communities}
        tables["graph_statistics"].append({**prefix, **stats})
        table_data = {
            "random_graph_metrics": nulls,
            "small_world_comparison": null_comparison,
            "community_trials": trials,
            "community_stability": stability,
            "communities": [
                {
                    key: row[key]
                    for key in ("id", "name", "community", "community_degree", "community_pagerank")
                }
                for row in artists
            ],
            "community_summary": communities,
            "centrality": artists,
            "pagerank": [{key: row[key] for key in ("id", "name", "rank", "pagerank")} for row in artists],
            "top10_pagerank": artists[:10],
            "top20_pagerank": artists[:20],
            "k_core": [{key: row[key] for key in ("id", "name", "core", "community")} for row in artists],
            "bridge_artists": sorted(
                (row for row in artists if row["bridge_communities"]),
                key=lambda row: (-row["betweenness"], -row["bridge_communities"], row["id"]),
            ),
            "shortest_path_distribution": [
                {"distance": length, "pairs": count} for length, count in sorted(histogram.items())
            ],
            "degree_distribution": [
                {"degree": degree, "artists": count}
                for degree, count in sorted(Counter(dict(graph.degree()).values()).items())
            ],
            "component_sizes": [
                {"component": index, "artists": len(component)}
                for index, component in enumerate(ordered_components(graph), 1)
            ],
        }
        for name, rows in table_data.items():
            tables[name].extend({**prefix, **row} for row in rows)
        for left, right in combinations(SCORES, 2):
            tables["ranking_correlation"].append(
                {
                    **prefix,
                    "comparison": "centrality_metrics",
                    "metric_left": left,
                    "metric_right": right,
                    "common_artists": len(artists),
                    "paired_scores": sum(row[left] is not None and row[right] is not None for row in artists),
                    "spearman": _spearman((row[left] for row in artists), (row[right] for row in artists)),
                }
            )

    corr, delta = _comparisons(
        "strict_to_working", policies["strict"]["artists"], policies["working"]["artists"]
    )
    tables["ranking_correlation"].extend({"snapshot_id": snapshot, **row} for row in corr)
    tables["ranking_changes"].extend(
        {"snapshot_id": snapshot, "comparison": "strict_to_working", **row} for row in delta
    )
    if comparison is not None:
        for policy, scope in policies.items():
            before = comparison["policies"][policy]
            label = f"{comparison['snapshot_id']}_to_{snapshot}_{policy}"
            corr, delta = _comparisons(label, before["artists"], scope["artists"])
            tables["ranking_correlation"].extend(
                {"snapshot_id": snapshot, "policy": policy, **row} for row in corr
            )
            tables["ranking_changes"].extend(
                {"snapshot_id": snapshot, "policy": policy, **row} for row in delta
            )
            for key, value in scope["statistics"].items():
                initial = before["statistics"].get(key)
                tables["enrichment_impact"].append(
                    {
                        "snapshot_before": comparison["snapshot_id"],
                        "snapshot_after": snapshot,
                        "policy": policy,
                        "metric": key,
                        "before": initial,
                        "after": value,
                        "delta": value - initial if value is not None and initial is not None else None,
                    }
                )
    for name, rows in sorted(tables.items()):
        write_table(out / f"{name}.csv", rows)
    _site(out, {"snapshot_id": snapshot, "policies": policies})
    from vietmusicgraph.visualization.network_figures import make_figures

    make_figures(out / "figures", graphs, policies, tables, config["seed"])
    return {
        "snapshot_id": snapshot,
        "policies": metadata,
        "rank_sensitivity": [row for row in corr if row["metric_left"] == "pagerank"]
        if comparison is None
        else [
            row
            for row in tables["ranking_correlation"]
            if row["comparison"] != "centrality_metrics" and row["metric_left"] == "pagerank"
        ],
        "unavailable_methods": skipped,
        "comparison_snapshot": comparison["snapshot_id"] if comparison is not None else None,
    }


def _versions() -> dict:
    values = {}
    for package in ("networkx", "numpy", "scipy", "matplotlib", "igraph", "leidenalg"):
        try:
            values[package] = version(package)
        except PackageNotFoundError:
            values[package] = None
    return values


def run_network_analysis(
    snapshot_path: Path,
    output_dir: Path,
    config_path: Path,
    *,
    reports_dir: Path | None = None,
    comparison_dir: Path | None = None,
) -> dict:
    """Run and cache strict/working analysis. Each result uses its own output directory."""
    if snapshot_path.is_dir():
        verify_run(snapshot_path)
        snapshot_path = snapshot_path / "preview.json"
    cfg = _load_config(config_path)
    comparison = comparison_dir / "artist_metrics.json" if comparison_dir else None
    identity = {
        "snapshot_sha256": sha256(snapshot_path),
        "config_sha256": sha256(config_path),
        "comparison_sha256": sha256(comparison) if comparison else None,
        "versions": _versions(),
    }
    summary_file = output_dir / "analysis_summary.json"
    manifest_file = output_dir / "analysis_manifest.json"
    with file_lock(output_dir / ".analysis.lock"):
        if manifest_file.is_file():
            manifest = read_json(manifest_file)
            if manifest["inputs"] != identity:
                raise ValueError("Network result directory is already frozen for other inputs")
            for relative, digest in manifest["outputs"].items():
                if sha256(output_dir / relative) != digest:
                    raise ValueError(f"Network output mismatch: {relative}")
            summary = read_json(summary_file)
        else:
            preview = read_preview(snapshot_path)
            summary = _run(preview, output_dir, cfg, read_json(comparison) if comparison else None)
            atomic_json(summary_file, summary)
            atomic_json(
                manifest_file,
                {
                    "inputs": identity,
                    "snapshot_id": summary["snapshot_id"],
                    "configuration": cfg,
                    "outputs": {
                        file.relative_to(output_dir).as_posix(): sha256(file)
                        for file in sorted(output_dir.rglob("*"))
                        if file.is_file() and not file.name.startswith(".")
                    },
                },
            )
    if reports_dir is not None:
        from .network_report import write_network_report

        write_network_report(reports_dir, summary, output_dir, config_path, cfg)
    return summary
