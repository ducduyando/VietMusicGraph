"""Measure how collaboration-network conclusions depend on song clique weights."""

from collections import Counter, defaultdict

import networkx as nx
from scipy.stats import spearmanr

from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run

from .network_metrics import adjusted_rand, topology_statistics
from .network_projection import project_artist_network


def _product_sizes(graph):
    artists = defaultdict(set)
    for a, b, row in graph.edges(data=True):
        for support in row["supports"]:
            artists[support["product_id"]].update((a, b))
    return {key: len(group) for key, group in artists.items()}


def projection_variants(graph, *, exclude_products=3):
    sizes = _product_sizes(graph)
    largest = sorted(sizes, key=lambda key: (-sizes[key], key))[:exclude_products]
    fractionally_weighted, omitted = graph.copy(), nx.Graph()
    omitted.add_nodes_from(graph.nodes(data=True))
    for a, b, attributes in graph.edges(data=True):
        products = {row["product_id"] for row in attributes["supports"]}
        fractionally_weighted[a][b]["weight"] = sum(1 / (sizes[key] - 1) for key in products)
        retained = products - set(largest)
        if retained:
            omitted.add_edge(a, b, weight=len(retained))
    return (
        {
            "shared_song": graph,
            "fractional_newman": fractionally_weighted,
            "without_largest_song_cliques": omitted,
        },
        sizes,
        largest,
    )


def _signature(graph, seed):
    ranks = nx.pagerank(graph, weight="weight", max_iter=500, tol=1e-10)
    groups = (
        nx.community.louvain_communities(graph, weight="weight", seed=seed)
        if graph.edges
        else [{node} for node in graph]
    )
    cores = nx.core_number(graph)
    nucleus = {node for node, core in cores.items() if core == max(cores.values(), default=0) and core > 0}
    return (
        ranks,
        {node: i for i, group in enumerate(groups) for node in group},
        nucleus,
        max(cores.values(), default=0),
    )


def run_projection_sensitivity(snapshots, output, *, seed, exclude_products=3):
    rows, contributions, growth = [], [], []
    snapshots_info = {}
    base_pairs = {}
    baseline_credits = None
    for label, path in snapshots.items():
        snapshot = verify_run(path)
        snapshots_info[label] = {"id": snapshot["id"], "manifest_sha256": sha256(path / "manifest.json")}
        graph = read_preview(path / "preview.json")
        names = {node["id"]: node["name"] for node in graph["nodes"]}
        relationship_types = {relationship_id(edge): edge["relation"] for edge in graph["edges"]}
        if baseline_credits is None:
            baseline_credits = relationship_types.keys()
        for policy in ("strict", "working"):
            network = project_artist_network(graph, policy)
            variants, sizes, largest = projection_variants(network, exclude_products=exclude_products)
            pairs = {tuple(sorted(pair)) for pair in network.edges}
            baseline = base_pairs.setdefault(policy, pairs)
            product_gains, role_gains = Counter(), defaultdict(set)
            for a, b, attrs in network.edges(data=True):
                if tuple(sorted((a, b))) not in baseline:
                    for support in attrs["supports"]:
                        product_gains[support["product_id"]] += 1
                        for edge_id in set(support["relationship_ids"]) - baseline_credits:
                            role_gains[relationship_types[edge_id]].add(tuple(sorted((a, b))))
            growth.extend(
                {
                    "snapshot": label,
                    "policy": policy,
                    "relation": role,
                    "supporting_added_pairs": len(added_pairs),
                }
                for role, added_pairs in role_gains.items()
            )
            contributions.extend(
                {
                    "snapshot": label,
                    "policy": policy,
                    "product_id": identifier,
                    "product_name": names[identifier],
                    "participants": size,
                    "potential_pairs": size * (size - 1) // 2,
                    "new_pairs_supported": product_gains[identifier],
                    "excluded_in_sensitivity": identifier in largest,
                }
                for identifier, size in sorted(sizes.items(), key=lambda t: (-t[1], t[0]))
            )
            primary = _signature(network, seed)
            for name, variant in variants.items():
                ranks, memberships, nucleus, core = (
                    _signature(variant, seed) if name != "shared_song" else primary
                )
                topology, _ = topology_statistics(variant)
                common = sorted(ranks)
                correlation = spearmanr([primary[0][i] for i in common], [ranks[i] for i in common]).statistic
                top = {node for node, _ in sorted(ranks.items(), key=lambda row: (-row[1], row[0]))[:10]}
                primary_top = {
                    node for node, _ in sorted(primary[0].items(), key=lambda row: (-row[1], row[0]))[:10]
                }
                rows.append(
                    {
                        "snapshot": label,
                        "policy": policy,
                        "projection": name,
                        **topology,
                        "pagerank_spearman": float(correlation) if correlation == correlation else None,
                        "pagerank_top10_overlap": len(primary_top & top),
                        "community_ari": adjusted_rand(primary[1], memberships, common),
                        "max_core": core,
                        "nucleus_size": len(nucleus),
                        "nucleus_jaccard": len(nucleus & primary[2]) / max(1, len(nucleus | primary[2])),
                        "distinct_pairs_added_since_g0": len(pairs - baseline),
                        "largest_product_participants": max(sizes.values(), default=0),
                    }
                )
    write_table(output / "projection_sensitivity.csv", rows)
    write_table(output / "product_contributions.csv", contributions)
    write_table(output / "network_enrichment_impact.csv", growth)
    summary = {
        "status": "PASS",
        "seed": seed,
        "largest_products_excluded": exclude_products,
        "snapshots": snapshots_info,
        "comparison_rows": len(rows),
        "growth_attribution": "non-exclusive source product and credit supports",
    }
    atomic_json(output / "analysis_manifest.json", summary)
    return summary
