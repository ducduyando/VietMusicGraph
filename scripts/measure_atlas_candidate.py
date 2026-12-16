"""Measure in-memory structural and projected-network outcomes."""

import argparse
from final_career_sna import bootstrap_null_intervals
import networkx as nx
from collections import Counter
from pathlib import Path
from random import Random
from statistics import fmean

from vietmusicgraph.analytics.career_networks import project_layers
from vietmusicgraph.analytics.network_analysis import _load_config, _scores
from vietmusicgraph.analytics.network_metrics import (
    community_trials,
    null_metrics,
    summarize_nulls,
    topology_statistics,
)
from vietmusicgraph.analytics.network_projection import project_artist_network
from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.graph_quality import evidence_complete, source_name, stratified
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run
from vietmusicgraph.workflows.atlas_integration import merge
from hashlib import sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "atlas", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--primary-nulls", action="store_true")
    args = parser.parse_args()
    for path in (args.baseline, args.atlas):
        verify_run(path)
    old, atlas = (read_preview(p / "preview.json") for p in (args.baseline, args.atlas))
    graph, _, _, _ = merge(old, atlas, "atlas-conditional", {})
    args.output.mkdir(parents=True, exist_ok=True)
    seed = 20261216
    rng = Random(seed)
    edges = rng.sample(graph["edges"], 200)
    nodes = rng.sample(graph["nodes"], 100)
    supplemental = stratified(
        [e for e in graph["edges"] if e["integration_origin"] == "atlas"],
        lambda e: (e["relation"], source_name(e["source_url"])),
        100,
        seed,
    )

    def digest(ids):
        return sha256("\n".join(ids).encode()).hexdigest()

    atomic_json(
        args.output / "quality_sample_receipt.json",
        {
            "seed": seed,
            "random_edge_count": len(edges),
            "random_entity_count": len(nodes),
            "stratified_new_edge_count": len(supplemental),
            "edge_lock": digest(map(relationship_id, edges)),
            "entity_lock": digest(n["id"] for n in nodes),
            "stratified_lock": digest(map(relationship_id, supplemental)),
            "edge_origins": dict(Counter(e["integration_origin"] for e in edges)),
            "entity_origins": dict(Counter(n["integration_origin"] for n in nodes)),
            "edge_records_with_complete_fields": sum(map(evidence_complete, edges)),
            "entity_records_with_source_url": sum(bool(n.get("source_urls")) for n in nodes),
            "facts_adjudicated": 0,
        },
    )
    cfg = _load_config(Path("configs/network_analysis.yaml"))
    topology, distributions, null_results = [], [], []
    for label, preview in (("official", old), ("atlas_candidate", graph)):
        for policy in ("strict", "working"):
            for name, view in (
                ("music_credit", project_artist_network(preview, policy)),
                ("direct_artist", project_layers(preview, policy)["combined"]),
            ):
                tags = {"graph": label, "policy": policy, "projection": name}
                names = {node["id"]: node["name"] for node in preview["nodes"]}
                nx.set_node_attributes(view, names, "name")
                stats, _ = topology_statistics(view)
                trials, _, primary, _ = community_trials(view, cfg)
                ranks, _ = _scores(view, cfg, primary)
                topology.append(
                    {
                        **tags,
                        **stats,
                        "communities": primary["communities"],
                        "modularity": primary["modularity"],
                        "community_trials": len(trials),
                        "max_core": max(r["core"] for r in ranks),
                        "max_betweenness": max(r["betweenness"] for r in ranks),
                        "mean_pagerank": fmean(r["pagerank"] for r in ranks),
                    }
                )
                for metric in ("core", "degree"):
                    counts = Counter(row[metric] for row in ranks)
                    distributions.extend(
                        {**tags, "metric": metric, "value": value, "count": count}
                        for value, count in sorted(counts.items())
                    )
                if args.primary_nulls and name == "music_credit":
                    nulls = null_metrics(
                        view, cfg["seed"], cfg["null_realizations"], cfg["degree_swap_attempts_per_edge"]
                    )
                    intervals = bootstrap_null_intervals(stats, nulls, cfg["seed"], cfg["bootstrap_samples"])
                    null_results.extend(
                        {**tags, **row, **intervals.get(row["model"], {})}
                        for row in summarize_nulls(stats, nulls, cfg["seed"], cfg["bootstrap_samples"])
                    )
                    write_table(args.output / "primary_small_world.csv", null_results)
                print(tags, stats["edges"], flush=True)
    write_table(args.output / "topology.csv", topology)
    write_table(args.output / "distributions.csv", distributions)


if __name__ == "__main__":
    main()
