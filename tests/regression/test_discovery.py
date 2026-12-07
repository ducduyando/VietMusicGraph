import json
import unittest
from pathlib import Path

from vietmusicgraph.ingestion.crawler import DualSeedBFS
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.identity_resolution import CandidateRegistry


class Replay:
    is_replay = True
    work = {}


class V14BfsTests(unittest.TestCase):
    def setUp(self):
        seeds = [
            {"name": "Seed", "itunes_artist_id": "1", "primary_role": "performer"},
            {"name": "Guest", "itunes_artist_id": "2", "primary_role": "performer"},
        ]
        self.registry = CandidateRegistry(seeds)
        self.graph = RebuildGraph("test")

    def test_out_of_depth_title_guest_is_review_only(self):
        bfs = DualSeedBFS(self.graph, self.registry, max_depth=0)
        record = {
            "wrapperType": "track",
            "kind": "song",
            "trackId": 5,
            "trackName": "A (feat. Guest)",
            "artistId": 1,
        }
        bfs._song(record, depth=0, source_artist_id="1")
        self.assertNotIn("itunes:artist:2", self.graph.nodes)
        self.assertFalse(any(e["relation"] == "FEATURED_ON" for e in self.graph.edges.values()))
        self.assertTrue(any(r["reason"] == "outside_max_depth" for r in bfs.state["review"]))

    def test_missing_replay_is_not_crawled(self):
        bfs = DualSeedBFS(self.graph, self.registry, max_depth=2)
        bfs.enqueue("1")
        self.assertTrue(bfs.step(Replay()))
        self.assertEqual([], bfs.state["visited_artist_ids"])
        self.assertEqual("source_checkpoint_missing", bfs.state["coverage"]["1"]["crawl_status"])
        self.assertNotIn("itunes:artist:1", self.graph.nodes)

    def test_depth_two_does_not_enroll_depth_three(self):
        bfs = DualSeedBFS(self.graph, self.registry, max_depth=2)
        bfs._song(
            {
                "wrapperType": "track",
                "kind": "song",
                "trackId": 5,
                "trackName": "A (ft. Guest)",
                "artistId": 1,
            },
            depth=2,
            source_artist_id="1",
        )
        self.assertNotIn("itunes:artist:2", self.graph.nodes)


class V14PreviewTests(unittest.TestCase):
    def test_preserves_baseline_if_preview_exists(self):
        root = Path(__file__).resolve().parents[2]
        base = root / "data/runs/vmg-graph-fix-v1.3-001/preview.json"
        preview = root / "data/runs/vmg-v1.4-002/preview.json"
        if not base.exists() or not preview.exists():
            self.skipTest("Local snapshots absent")
        b, p = (json.loads(x.read_text(encoding="utf-8")) for x in (base, preview))
        self.assertTrue({n["id"] for n in b["nodes"]} <= {n["id"] for n in p["nodes"]})
        self.assertTrue(
            {
                (
                    e["source"],
                    e["relation"],
                    e["target"],
                    e.get("stage_scope") or e.get("competition_id") or "",
                )
                for e in b["edges"]
            }
            <= {
                (
                    e["source"],
                    e["relation"],
                    e["target"],
                    e.get("stage_scope") or e.get("competition_id") or "",
                )
                for e in p["edges"]
            }
        )
        self.assertEqual(0, p["metrics"]["live_api_calls"])

    def test_replay_does_not_promote_historical_title_candidates(self):
        root = Path(__file__).resolve().parents[2]
        preview = root / "data/runs/vmg-v1.4-003/preview.json"
        if not preview.exists():
            self.skipTest("Local V1.4 preview absent")
        data = json.loads(preview.read_text(encoding="utf-8"))
        self.assertEqual(1, data["metrics"]["new_artists"])
        self.assertEqual(91, data["metrics"]["new_studio_songs"])
        self.assertEqual(
            {"PERFORMED": 91, "RELEASED": 2, "CONTAINS": 24}, data["metrics"]["new_edges_by_relation"]
        )


if __name__ == "__main__":
    unittest.main()
