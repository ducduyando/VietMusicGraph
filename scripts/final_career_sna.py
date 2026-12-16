"""Measure frozen G0/G2 artist projections with shared network estimators."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256 as hash_bytes
import json
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
import numpy as np

from vietmusicgraph.analytics.career_networks import LAYERS, project_layers
from vietmusicgraph.analytics.network_analysis import _load_config, _scores, _spearman, _versions
from vietmusicgraph.analytics.network_metrics import (
    adjusted_rand,
    community_trials,
    null_metrics,
    summarize_nulls,
    topology_statistics,
)
from vietmusicgraph.analytics.network_projection import POLICIES, project_artist_network
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.graph_quality import eligibility
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run

METRICS = ("degree", "weighted_degree", "pagerank", "betweenness", "closeness")


def separate_cliques(graph):
    sizes = defaultdict(set)
    for a, b, record in graph.edges(data=True):
        for support in record["supports"]:
            sizes[support["product_id"]].update((a, b))
    reduced = nx.create_empty_copy(graph)
    fractional = nx.create_empty_copy(graph)
    for a, b, record in graph.edges(data=True):
        products = [s["product_id"] for s in record["supports"]]
        kept = sum(len(sizes[p]) == 2 for p in products)
        if kept:
            reduced.add_edge(a, b, weight=kept)
        fractional.add_edge(a, b, weight=sum(1 / (len(sizes[p]) - 1) for p in products))
    return reduced, fractional


def combined(artists, layers, omitted=None):
    g = nx.Graph()
    g.add_nodes_from(artists.items())
    for layer, graph in layers.items():
        if layer != omitted:
            for a, b, data in graph.edges(data=True):
                if a in g and b in g and a != b:
                    weight = data.get("weight", 1)
                    if g.has_edge(a, b):
                        g[a][b]["weight"] += weight
                    else:
                        g.add_edge(a, b, weight=weight)
    return g


def bootstrap_null_intervals(stats, rows, seed, draws):
    intervals = {}
    rng = np.random.default_rng(seed)
    for model in sorted({r["model"] for r in rows}):
        usable = [
            (r["transitivity"], r["mean_path_length"])
            for r in rows
            if r["model"] == model and r["transitivity"] is not None and r["mean_path_length"] is not None
        ]
        if not usable:
            intervals[model] = {}
            continue
        observed = np.asarray(usable)
        c, length = observed[rng.integers(len(observed), size=(draws, len(observed)))].mean(axis=1).T
        samples = {"c_random": c, "l_random": length, "lambda": stats["mean_path_length"] / length}
        if stats["lcc_transitivity"] is not None:
            samples["gamma"] = stats["lcc_transitivity"] / c[c > 0]
        intervals[model] = {
            f"{field}_ci95_{side}": float(np.quantile(values, q)) if values.size else None
            for field, values in samples.items()
            for side, q in (("low", 0.025), ("high", 0.975))
        }
    return intervals


def draw(out, rows):
    projections = ("music_credit", "direct_artists", "combined_artists", "management")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), layout="constrained")
    for axis, metric, label in zip(
        axes, ("lcc_ratio", "global_efficiency"), ("LCC coverage", "Global efficiency"), strict=True
    ):
        for index, stage in enumerate(("G0", "G2")):
            values = {
                r["projection"]: r[metric] for r in rows if r["stage"] == stage and r["policy"] == "working"
            }
            axis.bar(
                [x + (index - 0.5) * 0.32 for x in range(4)],
                [values[k] for k in projections],
                0.32,
                label=stage,
            )
        axis.set_xticks(
            range(4),
            ("Music credit", "Direct artists", "Combined artists", "Management"),
            rotation=18,
            ha="right",
        )
        axis.set_ylabel(label)
        axis.legend(frameon=False)
    for suffix in ("png", "svg"):
        fig.savefig(out / ("projection_comparison." + suffix), dpi=180)
    plt.close(fig)


def run(args, *, candidate=None, candidate_digest=None, aggregates_only=False, null_workers=1):
    cfg = _load_config(args.config)
    seed = cfg["seed"]
    paths = {"G0": args.g0, "G2": args.g2}
    previews = {}
    for label, folder in paths.items():
        if label == "G2" and candidate is not None:
            previews[label] = candidate
        else:
            verify_run(folder)
            previews[label] = read_preview(folder / "preview.json")
    if candidate is None and previews["G2"]["run_id"] not in {
        "career-relations-full-inference-g2",
        "G3-semantic-corrected",
    }:
        raise ValueError("Unexpected comparison snapshot")
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    identity = {
        "snapshots": {
            k: {
                "id": previews[k]["run_id"],
                "sha256": candidate_digest
                if k == "G2" and candidate is not None
                else sha256(p / "preview.json"),
            }
            for k, p in paths.items()
        },
        "configuration": cfg,
        **({"aggregates_only": True} if aggregates_only else {}),
        "versions": _versions(),
        "code_sha256": sha256(Path(__file__)),
    }
    manifest = out / "run_manifest.json"
    if manifest.exists() and read_json(manifest)["identity"] == identity:
        if all(sha256(out / k) == v for k, v in read_json(manifest)["outputs"].items()):
            return
        raise ValueError("A frozen result file has changed")
    null_cache = out / ".null_cache"
    null_cache.mkdir(exist_ok=True)
    tables = defaultdict(list)
    rankings = {}
    analytics = defaultdict(dict)
    measurements = {}
    for stage, preview in previews.items():
        names = {n["id"]: {"name": n["name"], "type": n["type"]} for n in preview["nodes"]}
        artists = {k: v for k, v in names.items() if v["type"] == "Artist"}
        for policy in POLICIES:
            music = project_artist_network(preview, policy)
            layers = project_layers(preview, policy)
            direct = {k: layers[k] for k in LAYERS if k != "management"}
            components = {"music_credit": music, **direct}
            membership = nx.Graph()
            membership.add_nodes_from(artists)
            for edge in preview["edges"]:
                if edge["relation"] == "MEMBER_OF" and eligibility(edge) in POLICIES[policy]:
                    membership.add_edge(edge["source"], edge["target"], weight=1)
            pooled = combined(artists, components)
            reduced, fractional = separate_cliques(music)
            variants = {f"without_{k}": combined(artists, components, k) for k in components}
            variants["without_management"] = pooled
            variants["without_large_credit_cliques"] = combined(artists, {**direct, "music_credit": reduced})
            variants["fractional_credit_weight"] = combined(artists, {**direct, "music_credit": fractional})
            projections = {
                "music_credit": music,
                **{k: layers[k] for k in LAYERS},
                "artist_collective_membership": membership,
                "direct_artists": layers["combined"],
                "combined_artists": pooled,
                "music_credit_pairs_only": reduced,
                "music_credit_fractional": fractional,
                **variants,
            }
            outcomes = {}
            for name, native in projections.items():
                graph = native.to_undirected() if native.is_directed() else native.copy()
                graph.remove_edges_from(nx.selfloop_edges(graph))
                nx.set_node_attributes(graph, {n: names[n]["name"] for n in graph}, "name")
                context = {
                    "stage": stage,
                    "snapshot_id": preview["run_id"],
                    "policy": policy,
                    "seed": seed,
                    "projection": name,
                    "native_directed": native.is_directed(),
                }
                stats, _ = topology_statistics(graph)
                key = hash_bytes(
                    json.dumps(
                        [sorted(graph), sorted(tuple(sorted(e)) for e in graph.edges), cfg], sort_keys=True
                    ).encode()
                ).hexdigest()
                cache = null_cache / (key + ".json")
                if cache.is_file():
                    random = read_json(cache)
                else:
                    random = null_metrics(
                        graph,
                        seed,
                        cfg["null_realizations"],
                        cfg["degree_swap_attempts_per_edge"],
                        workers=null_workers,
                    )
                    atomic_json(cache, random)
                small = summarize_nulls(stats, random, seed, cfg["bootstrap_samples"])
                weighted_key = (
                    key,
                    tuple(sorted((min(a, b), max(a, b), d["weight"]) for a, b, d in graph.edges(data=True))),
                )
                if weighted_key not in measurements:
                    trials, stability, primary, skips = community_trials(graph, cfg)
                    ranks, groups = _scores(graph, cfg, primary)
                    measurements[weighted_key] = (trials, stability, primary, skips, ranks, groups)
                trials, stability, primary, skips, ranks, groups = measurements[weighted_key]
                by_node = {r["id"]: r for r in ranks}
                core = max((r["core"] for r in ranks), default=0)
                tables["topology"].append(
                    {
                        **context,
                        **stats,
                        "max_core": core,
                        "modularity": primary["modularity"],
                        "communities": primary["communities"],
                    }
                )
                intervals = (
                    bootstrap_null_intervals(stats, random, seed, cfg["bootstrap_samples"])
                    if stats["mean_path_length"]
                    else {}
                )
                for s in small:
                    null_c, null_length = s["mean_null_transitivity"], s["mean_null_path_length"]
                    tables["small_world"].append(
                        {
                            **context,
                            **s,
                            **intervals.get(s["model"], {}),
                            "gamma": s["observed_transitivity"] / null_c
                            if null_c and s["observed_transitivity"] is not None
                            else None,
                            "lambda": s["observed_mean_path_length"] / null_length
                            if null_length and s["observed_mean_path_length"] is not None
                            else None,
                        }
                    )
                if name not in variants:
                    for output, rows in (
                        ("null_replicates", random),
                        ("community_trials", trials),
                        ("community_stability", stability),
                        (
                            "community_distribution",
                            [
                                {key: value for key, value in group.items() if key != "representatives"}
                                for group in groups
                            ]
                            if aggregates_only
                            else groups,
                        ),
                        ("unavailable", skips),
                        ("centrality", ranks),
                        (
                            "coreness",
                            [
                                {"core": k, "nodes": n}
                                for k, n in sorted(Counter(r["core"] for r in ranks).items())
                            ],
                        ),
                        ("nucleus", [r for r in ranks if core > 0 and r["core"] == core]),
                        (
                            "bridges",
                            sorted(
                                (r for r in ranks if r["bridge_communities"] > 0),
                                key=lambda r: -r["betweenness"],
                            )[:20],
                        ),
                    ):
                        tables[output].extend({**context, **r} for r in rows)
                    if name not in variants:
                        rankings[stage, policy, name] = {}
                        for metric in METRICS:
                            ranked = sorted(
                                (r for r in ranks if r["id"] in artists), key=lambda r: (-r[metric], r["id"])
                            )
                            rankings[stage, policy, name][metric] = {
                                r["id"]: (i, r[metric]) for i, r in enumerate(ranked, 1)
                            }
                            tables["top20"].extend(
                                {
                                    **context,
                                    "metric": metric,
                                    "rank": i,
                                    "artist_id": r["id"],
                                    "name": r["name"],
                                    "value": r[metric],
                                }
                                for i, r in enumerate(ranked[:20], 1)
                            )
                if name == "music_credit":
                    analytics[stage][policy] = {"artists": ranks, "statistics": stats}
                outcomes[name] = (stats, by_node, primary, small)
                print(stage, policy, name, stats["edges"], flush=True)
            base, left, partition, nulls = outcomes["combined_artists"]
            for name in variants:
                stats, right, alternate, sample = outcomes[name]
                ids = sorted(left.keys() & right.keys())
                for x, y in zip(nulls, sample, strict=True):
                    tables["sensitivity"].append(
                        {
                            "snapshot_id": preview["run_id"],
                            "stage": stage,
                            "policy": policy,
                            "seed": seed,
                            "variant": name,
                            "null_model": x["model"],
                            "edges_before": base["edges"],
                            "edges_after": stats["edges"],
                            "lcc_before": base["lcc_ratio"],
                            "lcc_after": stats["lcc_ratio"],
                            "communities_before": partition["communities"],
                            "communities_after": alternate["communities"],
                            "modularity_before": partition["modularity"],
                            "modularity_after": alternate["modularity"],
                            "partition_ari": adjusted_rand(
                                partition["membership"], alternate["membership"], ids
                            ),
                            "pagerank_spearman": _spearman(
                                [left[i]["pagerank"] for i in ids], [right[i]["pagerank"] for i in ids]
                            ),
                            "sigma_before": x["sigma"],
                            "sigma_after": y["sigma"],
                        }
                    )
    for (stage, policy, name), before in rankings.items():
        if stage != "G0":
            continue
        after = rankings["G2", policy, name]
        for metric in METRICS:
            for node in sorted(before[metric].keys() & after[metric].keys()):
                rank_before, a = before[metric][node]
                r, b = after[metric][node]
                tables["rank_changes"].append(
                    {
                        "g0": previews["G0"]["run_id"],
                        "g2": previews["G2"]["run_id"],
                        "policy": policy,
                        "seed": seed,
                        "projection": name,
                        "metric": metric,
                        "artist_id": node,
                        "rank_g0": rank_before,
                        "rank_g2": r,
                        "places_gained": rank_before - r,
                        "value_g0": a,
                        "value_g2": b,
                    }
                )
    if aggregates_only:
        tables = {
            k: v
            for k, v in tables.items()
            if k
            in {
                "topology",
                "small_world",
                "null_replicates",
                "community_trials",
                "community_stability",
                "coreness",
                "sensitivity",
                "community_distribution",
                "degree_distribution",
            }
        }
    for name, rows in sorted(tables.items()):
        write_table(out / (name + ".csv"), rows)
    atomic_json(out / "summary.json", {"topology": tables["topology"], "small_world": tables["small_world"]})
    draw(out, tables["topology"])
    for stage, policies in ({} if aggregates_only else analytics).items():
        atomic_json(
            out / (stage + "_artist_metrics.json"),
            {"snapshot_id": previews[stage]["run_id"], "policies": policies},
        )
    atomic_json(
        manifest,
        {
            "identity": identity,
            "outputs": {p.name: sha256(p) for p in sorted(out.iterdir()) if p.is_file() and p != manifest},
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("g0", "g2", "output", "config"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())
