from pathlib import Path
import tempfile
import unittest

import networkx as nx
import yaml

from vietmusicgraph.analytics.network_analysis import _scores, run_network_analysis
from vietmusicgraph.analytics.network_metrics import (
    adjusted_rand,
    degree_null,
    null_metrics,
    ordered_components,
    topology_statistics,
)
from vietmusicgraph.analytics.network_projection import network_records, project_artist_network
from vietmusicgraph.core.io import atomic_json


def _node(identifier, kind):
    return {
        "id": identifier,
        "type": kind,
        "name": identifier,
        "run_id": "test",
        "source_urls": ["https://example.org/source"],
    }


def _credit(source, target, relation, status="source_supported_candidate"):
    return {
        "source": source,
        "target": target,
        "relation": relation,
        "validation_status": status,
        "attribution_method": "source_text",
        "storage_rights": "pending",
        "source_record": "test",
        "source_url": "https://example.org/source",
        "evidence": "Test credit",
        "run_id": "test",
    }


def _fixture():
    return {
        "run_id": "test",
        "scope": "local",
        "nodes": [
            *(_node(name, "Artist") for name in ("a", "b", "c")),
            *(_node(name, "Song") for name in ("s1", "s2")),
            _node("album", "Album"),
            _node("competition", "Competition"),
        ],
        "edges": [
            _credit("a", "s1", "PERFORMED"),
            _credit("a", "s1", "PRODUCED"),
            _credit("b", "s1", "FEATURED_ON"),
            _credit("a", "s2", "PERFORMED"),
            _credit("b", "s2", "SONGWRITER_OF", "inferred_candidate"),
            _credit("b", "album", "RELEASED"),
            _credit("c", "album", "RELEASED"),
            _credit("b", "competition", "CONTESTANT_IN"),
            _credit("c", "competition", "CONTESTANT_IN"),
        ],
    }


class NetworkAnalysisTests(unittest.TestCase):
    def test_projection_keeps_isolates_and_counts_songs(self):
        preview = _fixture()
        strict = project_artist_network(preview, "strict")
        working = project_artist_network(preview, "working")
        self.assertEqual(set(working.nodes), {"a", "b", "c"})
        self.assertEqual(set(working.edges), {("a", "b")})
        self.assertEqual(strict["a"]["b"]["weight"], 1)
        record = network_records(working)["edges"][0]
        self.assertEqual(record["product_ids"], ["s1", "s2"])
        self.assertEqual(record["weight"], 2)
        self.assertEqual(len(record["relationship_ids"]), 5)
        self.assertEqual(record["supports"][0]["roles"]["a"], ["PERFORMED", "PRODUCED"])

    def test_path_measures_and_global_efficiency_with_isolate(self):
        graph = nx.path_graph(3)
        graph.add_node(3)
        stats, paths = topology_statistics(graph)
        self.assertEqual(paths, {1: 2, 2: 1})
        self.assertAlmostEqual(stats["mean_path_length"], 4 / 3)
        self.assertAlmostEqual(stats["global_efficiency"], 5 / 12)
        self.assertEqual(stats["diameter"], 2)
        self.assertEqual(stats["lcc_ratio"], 0.75)

    def test_degree_null_preserves_modes(self):
        graph = nx.disjoint_union(nx.cycle_graph(8), nx.path_graph(6))
        graph.add_node(14)
        null, attempts, swaps = degree_null(graph, seed=77, attempts_per_edge=10)
        replay, *_ = degree_null(graph, seed=77, attempts_per_edge=10)
        self.assertEqual(ordered_components(graph), ordered_components(null))
        self.assertEqual(dict(graph.degree()), dict(null.degree()))
        self.assertGreater(swaps, 0)
        self.assertGreaterEqual(attempts, swaps)
        self.assertEqual(set(null.edges), set(replay.edges))

    def test_parallel_null_metrics_preserve_seed_order_and_distances(self):
        graph = nx.disjoint_union(nx.cycle_graph(8), nx.path_graph(6))
        rows = null_metrics(graph, seed=77, repetitions=4, attempts_per_edge=5)
        self.assertEqual(rows, null_metrics(graph, seed=77, repetitions=4, attempts_per_edge=5, workers=2))
        for row in rows:
            if row["model"] == "erdos_renyi_gnm":
                null = nx.gnm_random_graph(len(graph), graph.number_of_edges(), seed=row["seed"])
            else:
                null, _, _ = degree_null(graph, row["seed"], 5)
            largest = null.subgraph(ordered_components(null)[0])
            self.assertEqual(row["mean_path_length"], nx.average_shortest_path_length(largest))

    def test_scores_and_membership(self):
        graph = nx.path_graph(("a", "b", "c"))
        nx.set_node_attributes(graph, {node: node for node in graph}, "name")
        nx.set_edge_attributes(graph, 1, "weight")
        artists, communities = _scores(
            graph, {"pagerank_damping": 0.85}, {"membership": {"a": 1, "b": 1, "c": 2}}
        )
        self.assertEqual(artists[0]["id"], "b")
        self.assertAlmostEqual(artists[0]["pagerank"], 0.9 / 1.85)
        self.assertAlmostEqual(artists[0]["betweenness"], 1)
        self.assertEqual([row["core"] for row in artists], [1, 1, 1])
        self.assertEqual(communities[0]["internal_edges"], 1)
        self.assertEqual(communities[0]["external_edges"], 1)
        self.assertAlmostEqual(adjusted_rand({"a": 1, "b": 1, "c": 2}, {"a": 2, "b": 2, "c": 1}, graph), 1)

    def test_analysis_cache_verifies_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = root / "preview.json"
            config = root / "config.yaml"
            out = root / "out"
            atomic_json(snapshot, _fixture())
            config.write_text(
                yaml.safe_dump(
                    {
                        "seed": 2026,
                        "null_realizations": 2,
                        "bootstrap_samples": 2,
                        "degree_swap_attempts_per_edge": 2,
                        "pagerank_damping": 0.85,
                        "community_resolutions": [1.0],
                        "community_seeds": [2026, 23],
                        "primary_community_method": "louvain",
                        "primary_community_resolution": 1.0,
                        "community_methods": ["louvain"],
                    }
                ),
                encoding="utf-8",
            )
            result = run_network_analysis(snapshot, out, config)
            self.assertEqual(result, run_network_analysis(snapshot, out, config))
            self.assertEqual(result["policies"]["strict"]["statistics"]["isolates"], 1)
            (out / "artist_metrics.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Network output mismatch"):
                run_network_analysis(snapshot, out, config)
