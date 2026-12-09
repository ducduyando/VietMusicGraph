"""Measure relation layers without mixing artist collaboration and co-affiliation."""

from collections import defaultdict

import networkx as nx
from scipy.stats import spearmanr

from vietmusicgraph.analytics.network_metrics import (
    community_trials,
    null_metrics,
    summarize_nulls,
    topology_statistics,
)
from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.graph_quality import eligibility

LAYERS = {
    "exclusive_songwriting": {"WROTE_EXCLUSIVELY_FOR"},
    "performance": {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"},
    "management": {"MANAGED_BY", "SIGNED_TO_LABEL"},
    "mentorship": {"COACHED_BY"},
}


def project_layers(preview, policy):
    artists = sorted(row["id"] for row in preview["nodes"] if row["type"] == "Artist")
    levels = {"strict", "working_only"} if policy == "working" else {"strict"}
    graphs = {name: nx.Graph() if name == "performance" else nx.DiGraph() for name in LAYERS}
    combined = nx.Graph()
    for graph in (*graphs.values(), combined):
        graph.add_nodes_from(artists)
    labels = defaultdict(set)
    for row in preview["edges"]:
        if eligibility(row) not in levels:
            continue
        for name, predicates in LAYERS.items():
            if row["relation"] not in predicates:
                continue
            a, b = row["source"], row["target"]
            graphs[name].add_edge(a, b, weight=1)
            if name != "management":
                labels[tuple(sorted((a, b)))].add(name)
    for (a, b), categories in labels.items():
        combined.add_edge(a, b, weight=len(categories), categories=sorted(categories))
    return {**graphs, "combined": combined}


def measure_layers(preview, output):
    seed = 20261210
    config = {
        "seed": seed,
        "primary_community_method": "louvain",
        "primary_community_resolution": 1.0,
        "community_methods": ["louvain", "leiden"],
        "community_seeds": [seed, 23, 71],
        "community_resolutions": [1.0],
    }
    summaries, nodes, sensitivity, stability, nulls = [], [], [], [], []
    public = {"snapshot": preview["run_id"], "policies": {}}
    for policy in ("strict", "working"):
        layers = project_layers(preview, policy)
        public["policies"][policy] = {}
        for layer, graph in layers.items():
            simple = graph.to_undirected() if graph.is_directed() else graph.copy()
            stats, _ = topology_statistics(simple)
            degree = nx.betweenness_centrality(simple)
            ranks = nx.pagerank(graph, weight="weight")
            community, agreements, membership, skipped = community_trials(simple, config)
            core = nx.core_number(simple)
            summaries.append(
                {
                    "policy": policy,
                    "layer": layer,
                    "directed": graph.is_directed(),
                    "distinct_arcs": graph.number_of_edges(),
                    **stats,
                }
            )
            stability.extend({"policy": policy, "layer": layer, **row} for row in agreements)
            if stats["lcc_nodes"] >= 8 and stats["edges"] >= 8:
                observations = null_metrics(simple, seed, 20, 5)
                nulls.extend(
                    {"policy": policy, "layer": layer, **row}
                    for row in summarize_nulls(stats, observations, seed, 300)
                )
            public["policies"][policy][layer] = {
                "statistics": stats,
                "community_runs": len(community),
                "skipped": skipped,
            }
            for node in graph:
                nodes.append(
                    {
                        "policy": policy,
                        "layer": layer,
                        "entity_id": node,
                        "pagerank": ranks[node],
                        "degree": simple.degree(node),
                        "betweenness": degree[node],
                        "community": membership["membership"][node],
                        "core": core[node],
                    }
                )
        full = layers["combined"]
        ranks = nx.pagerank(full)
        for omitted in ("exclusive_songwriting", "performance", "mentorship"):
            graph = nx.Graph()
            graph.add_nodes_from(full)
            graph.add_weighted_edges_from(
                (a, b, len(set(d["categories"]) - {omitted}))
                for a, b, d in full.edges(data=True)
                if set(d["categories"]) - {omitted}
            )
            comparison = nx.pagerank(graph)
            statistic = (
                spearmanr(list(ranks.values()), [comparison[n] for n in ranks]).statistic
                if len(set(ranks.values())) > 1 and len(set(comparison.values())) > 1
                else None
            )
            sensitivity.append(
                {
                    "policy": policy,
                    "omitted_layer": omitted,
                    "remaining_pairs": graph.number_of_edges(),
                    "pagerank_spearman": statistic,
                }
            )
    write_table(output / "layer_statistics.csv", summaries)
    write_table(output / "layer_node_metrics.csv", nodes)
    write_table(output / "layer_sensitivity.csv", sensitivity)
    write_table(output / "layer_community_stability.csv", stability)
    write_table(output / "layer_null_comparison.csv", nulls)
    atomic_json(output / "layer_summary.json", public)
    return public
