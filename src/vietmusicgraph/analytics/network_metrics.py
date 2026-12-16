"""Topology metrics and reproducible null ensembles for the artist network."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import combinations
from random import Random
from statistics import fmean, stdev

import networkx as nx
import numpy as np
from scipy.sparse.csgraph import shortest_path

NULL_MODELS = ("erdos_renyi_gnm", "degree_preserving")


def ordered_components(graph: nx.Graph) -> list[set]:
    return sorted(nx.connected_components(graph), key=lambda nodes: (-len(nodes), min(nodes)))


def _path_counts(graph: nx.Graph) -> Counter:
    positions = {node: index for index, node in enumerate(graph)}
    return Counter(
        distance
        for source, lengths in nx.all_pairs_shortest_path_length(graph)
        for target, distance in lengths.items()
        if positions[target] > positions[source]
    )


def _weighted_mean(counts: Counter) -> float | None:
    total = counts.total()
    return sum(distance * n for distance, n in counts.items()) / total if total else None


def topology_statistics(graph: nx.Graph) -> tuple[dict, Counter]:
    components = ordered_components(graph)
    largest = graph.subgraph(components[0] if components else set())
    distances = _path_counts(largest)
    all_distances = distances.copy()
    for component in components[1:]:
        all_distances.update(_path_counts(graph.subgraph(component)))
    n, m, lcc_n = len(graph), graph.number_of_edges(), len(largest)
    return (
        {
            "nodes": n,
            "edges": m,
            "isolates": nx.number_of_isolates(graph),
            "components": len(components),
            "density": nx.density(graph),
            "mean_degree": 2 * m / n if n else None,
            "clustering": nx.average_clustering(graph) if n else None,
            "transitivity": nx.transitivity(graph) if n else None,
            "lcc_nodes": lcc_n,
            "lcc_edges": largest.number_of_edges(),
            "lcc_ratio": lcc_n / n if n else None,
            "lcc_transitivity": nx.transitivity(largest) if lcc_n >= 2 else None,
            "lcc_clustering": nx.average_clustering(largest) if lcc_n >= 2 else None,
            "mean_path_length": _weighted_mean(distances),
            "diameter": max(distances, default=0) if lcc_n else None,
            "global_efficiency": (
                2 * sum(count / distance for distance, count in all_distances.items()) / (n * (n - 1))
                if n >= 2
                else None
            ),
        },
        distances,
    )


def degree_null(graph: nx.Graph, seed: int, attempts_per_edge: int) -> tuple[nx.Graph, int, int]:
    """Preserve each vertex degree and the exact connected-component partition."""
    rng = Random(seed)
    result = nx.Graph()
    number_of_swaps = attempts = 0
    for members in ordered_components(graph):
        part = nx.Graph()
        part.add_nodes_from(sorted(members))
        part.add_edges_from(sorted(tuple(sorted(edge)) for edge in graph.subgraph(members).edges()))
        if len(part) >= 4 and part.number_of_edges() >= 2:
            part_attempts = attempts_per_edge * part.number_of_edges()
            attempts += part_attempts
            number_of_swaps += nx.connected_double_edge_swap(
                part, nswap=part_attempts, seed=rng.randrange(2**31)
            )
        result.add_nodes_from(part)
        result.add_edges_from(part.edges)
    return result, attempts, number_of_swaps


def _null_replicate(graph, attempts_per_edge, replicate):
    iteration, model, replicate_seed = replicate
    if model == "erdos_renyi_gnm":
        null = nx.gnm_random_graph(len(graph), graph.number_of_edges(), seed=replicate_seed)
        attempts = swaps = None
    else:
        null, attempts, swaps = degree_null(graph, replicate_seed, attempts_per_edge)
    components = ordered_components(null)
    largest = null.subgraph(components[0] if components else set())
    n_lcc = len(largest)
    mean_path = None
    if n_lcc >= 2:
        adjacency = nx.to_scipy_sparse_array(largest, dtype=np.float64, format="csr")
        distances = shortest_path(adjacency, method="D", directed=False, unweighted=True)
        mean_path = float(distances.sum()) / (n_lcc * (n_lcc - 1))
    return {
        "model": model,
        "replicate": iteration,
        "seed": replicate_seed,
        "nodes": len(null),
        "edges": null.number_of_edges(),
        "components": len(components),
        "lcc_nodes": n_lcc,
        "lcc_ratio": n_lcc / len(null) if len(null) else None,
        "transitivity": nx.transitivity(largest) if n_lcc >= 2 else None,
        "mean_path_length": mean_path,
        "swap_attempts": attempts,
        "successful_swaps": swaps,
    }


def null_metrics(
    graph: nx.Graph, seed: int, repetitions: int, attempts_per_edge: int, *, workers: int = 1
) -> list[dict]:
    """Match full-graph n and m. Take the LCC of every observation and replicate."""
    rng = Random(seed)
    replicates = [
        (iteration, model, rng.randrange(2**31))
        for iteration in range(1, repetitions + 1)
        for model in NULL_MODELS
    ]
    if workers == 1:
        return [_null_replicate(graph, attempts_per_edge, replicate) for replicate in replicates]
    structure = nx.Graph()
    structure.add_nodes_from(graph)
    structure.add_edges_from(graph.edges)
    measure = partial(_null_replicate, structure, attempts_per_edge)
    with ProcessPoolExecutor(max_workers=workers) as executor:
        return list(executor.map(measure, replicates, chunksize=4))


def _sigma(clustering, path_length, random_clustering, random_path) -> float | None:
    if clustering is None or not path_length or not random_clustering or not random_path:
        return None
    return (clustering / random_clustering) / (path_length / random_path)


def summarize_nulls(observed: dict, rows: list[dict], seed: int, bootstrap_samples: int) -> list[dict]:
    observed_c, observed_l = observed["lcc_transitivity"], observed["mean_path_length"]
    rng = Random(seed)
    summaries = []
    for model in NULL_MODELS:
        subset = [row for row in rows if row["model"] == model]
        pairs = [
            (row["transitivity"], row["mean_path_length"])
            for row in subset
            if row["transitivity"] is not None and row["mean_path_length"] is not None
        ]
        null_c = fmean(x for x, _ in pairs) if pairs else None
        null_l = fmean(y for _, y in pairs) if pairs else None
        bootstrap = []
        for _ in range(bootstrap_samples if pairs else 0):
            drawn = rng.choices(pairs, k=len(pairs))
            sigma_sample = _sigma(
                observed_c,
                observed_l,
                fmean(x for x, _ in drawn),
                fmean(y for _, y in drawn),
            )
            if sigma_sample is not None:
                bootstrap.append(sigma_sample)
        swaps = [row["successful_swaps"] for row in subset if row["successful_swaps"] is not None]
        ratios = [row["lcc_ratio"] for row in subset if row["lcc_ratio"] is not None]
        summaries.append(
            {
                "model": model,
                "replicates": len(subset),
                "valid_replicates": len(pairs),
                "observed_lcc_ratio": observed["lcc_ratio"],
                "mean_null_lcc_ratio": fmean(ratios) if ratios else None,
                "observed_transitivity": observed_c,
                "observed_mean_path_length": observed_l,
                "mean_null_transitivity": null_c,
                "sd_null_transitivity": stdev(x for x, _ in pairs) if len(pairs) >= 2 else None,
                "mean_null_path_length": null_l,
                "sd_null_path_length": stdev(y for _, y in pairs) if len(pairs) >= 2 else None,
                "sigma": _sigma(observed_c, observed_l, null_c, null_l),
                "sigma_bootstrap_low": float(np.quantile(bootstrap, 0.025)) if bootstrap else None,
                "sigma_bootstrap_high": float(np.quantile(bootstrap, 0.975)) if bootstrap else None,
                "valid_bootstrap_samples": len(bootstrap),
                "min_successful_swaps": min(swaps) if swaps else None,
                "median_successful_swaps": float(np.median(swaps)) if swaps else None,
            }
        )
    return summaries


def _choose_two(n: int) -> int:
    return n * (n - 1) // 2


def adjusted_rand(left: dict, right: dict, nodes) -> float | None:
    entries = [(left[node], right[node]) for node in nodes]
    n_pairs = _choose_two(len(entries))
    if n_pairs == 0:
        return None
    common = sum(_choose_two(n) for n in Counter(entries).values())
    row_pairs = sum(_choose_two(n) for n in Counter(x for x, _ in entries).values())
    col_pairs = sum(_choose_two(n) for n in Counter(y for _, y in entries).values())
    denominator = (row_pairs + col_pairs) * n_pairs - 2 * row_pairs * col_pairs
    return 2 * (common * n_pairs - row_pairs * col_pairs) / denominator if denominator else 1.0


def community_trials(graph: nx.Graph, config) -> tuple[list[dict], list[dict], dict, list[dict]]:
    trials, skipped = {}, []
    primary = (
        config["primary_community_method"],
        config["primary_community_resolution"],
        config["seed"],
    )
    for method in config["community_methods"]:
        if method == "leiden":
            try:
                import igraph as ig
                import leidenalg as la
            except ImportError:
                skipped.append({"method": "leiden", "reason": "Missing igraph or leidenalg"})
                continue
            positions = {node: index for index, node in enumerate(graph)}
            edges = list(graph.edges(data=True))
            igraph = ig.Graph(n=len(positions), edges=[(positions[a], positions[b]) for a, b, _ in edges])
            weights = [row["weight"] for _, _, row in edges]
        for resolution in config["community_resolutions"]:
            for seed in config["community_seeds"]:
                if graph.number_of_edges() == 0:
                    groups = [{node} for node in graph]
                elif method == "louvain":
                    groups = nx.community.louvain_communities(
                        graph, weight="weight", resolution=resolution, seed=seed
                    )
                else:
                    nodes = list(graph)
                    partition = la.find_partition(
                        igraph,
                        la.RBConfigurationVertexPartition,
                        weights=weights,
                        resolution_parameter=resolution,
                        seed=seed,
                    )
                    groups = [{nodes[index] for index in group} for group in partition]
                groups = sorted(groups, key=lambda group: (-len(group), min(group)))
                membership = {node: index for index, group in enumerate(groups, 1) for node in group}
                trials[(method, resolution, seed)] = {
                    "method": method,
                    "resolution": resolution,
                    "seed": seed,
                    "communities": len(groups),
                    "non_singleton_communities": sum(len(group) > 1 for group in groups),
                    "disconnected_communities": sum(
                        not nx.is_connected(graph.subgraph(group)) for group in groups
                    ),
                    "largest_community": max(map(len, groups), default=0),
                    "modularity": (
                        nx.community.modularity(graph, groups, weight="weight", resolution=resolution)
                        if graph.number_of_edges()
                        else None
                    ),
                    "membership": membership,
                }
    if primary not in trials:
        raise ValueError("Primary community method, resolution and seed must run")

    active = [node for node in graph if graph.degree(node) > 0]
    stability = []
    for left, right in combinations(trials.values(), 2):
        matched = sum(left[field] == right[field] for field in ("method", "resolution", "seed"))
        if matched != 2:
            continue
        stability.append(
            {
                **{
                    f"{side}_{field}": result[field]
                    for side, result in (("left", left), ("right", right))
                    for field in ("method", "resolution", "seed")
                },
                "ari_all": adjusted_rand(left["membership"], right["membership"], graph),
                "ari_active": adjusted_rand(left["membership"], right["membership"], active),
                "active_artists": len(active),
            }
        )
    summaries = [{key: value for key, value in row.items() if key != "membership"} for row in trials.values()]
    return summaries, stability, trials[primary], skipped
