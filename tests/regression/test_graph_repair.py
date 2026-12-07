"""V1.3 regression tests for partial tracklists and team captions."""

import json
import unittest
from pathlib import Path

from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.graph_repair import normalize_team_names, recover_partial_albums


class GraphRepairTests(unittest.TestCase):
    def test_partial_album_exact_ids_existing_songs_only(self):
        g = RebuildGraph("test")
        g.node("Artist", "itunes:artist:1", "Singer")
        g.node("Song", "itunes:song:10", "Known")
        row = {
            "collection_id": "2",
            "title": "EP - EP",
            "recovery_status": "resolved_partial",
            "expected_artist_id": "1",
        }
        records = [
            {
                "wrapperType": "collection",
                "collectionId": 2,
                "collectionType": "Album",
                "collectionName": "EP - EP",
                "trackCount": 3,
                "artistId": 1,
            },
            {"wrapperType": "track", "kind": "song", "collectionId": 2, "trackId": 10},
            {"wrapperType": "track", "kind": "song", "collectionId": 2, "trackId": 11},
        ]
        audit, added = recover_partial_albums(g, [row], records)
        self.assertEqual(audit[0]["status"], "materialized_partial")
        self.assertEqual(added["CONTAINS"], 1)
        self.assertFalse(g.nodes["itunes:album:2"]["tracklist_complete"])
        self.assertIn(("itunes:album:2", "CONTAINS", "itunes:song:10", ""), g.edges)
        self.assertNotIn("itunes:song:11", g.nodes)
        self.assertTrue(g.validate())

    def test_multitrack_title_single_held_for_review(self):
        g = RebuildGraph("test")
        g.node("Artist", "itunes:artist:1", "Singer")
        g.node("Song", "itunes:song:10", "Known")
        row = {"collection_id": "2", "title": "Release - Single", "recovery_status": "resolved_partial"}
        records = [
            {
                "wrapperType": "collection",
                "collectionId": 2,
                "collectionType": "Album",
                "collectionName": "Release - Single",
                "trackCount": 3,
                "artistId": 1,
            },
            {"wrapperType": "track", "kind": "song", "collectionId": 2, "trackId": 10},
        ]
        audit, added = recover_partial_albums(g, [row], records)
        self.assertEqual(audit[0]["reason"], "multitrack_single_title_needs_review")
        self.assertEqual(added, {})
        self.assertNotIn("itunes:album:2", g.nodes)

    def test_team_name_includes_season_without_changing_id(self):
        g = RebuildGraph("test")
        g.node("Competition", "c1", "Rap Việt mùa 1", series_name="Rap Việt", season=1)
        g.node("Competition", "c2", "Rap Việt mùa 2", series_name="Rap Việt", season=2)
        g.node("Collective", "t1", "Team Karik", collective_type="coach_team", competition_id="c1", season=1)
        g.node("Collective", "t2", "Đội Karik", collective_type="coach_team", competition_id="c2", season=2)
        changes = normalize_team_names(g)
        self.assertEqual(len(changes), 2)
        self.assertEqual(g.nodes["t1"]["name"], "Team Karik — Rap Việt mùa 1")
        self.assertEqual(g.nodes["t2"]["name"], "Team Karik — Rap Việt mùa 2")
        self.assertEqual(g.nodes["t2"]["source_label"], "Đội Karik")
        self.assertEqual(set(g.nodes), {"c1", "c2", "t1", "t2"})

    def test_completed_preview_preserves_mck_99(self):
        path = Path(__file__).resolve().parents[2] / "data/runs/vmg-graph-fix-v1.3-001/preview.json"
        if not path.exists():
            self.skipTest("V1.3 preview unavailable")
        x = json.loads(path.read_text(encoding="utf-8"))
        contains = [
            e for e in x["edges"] if e["relation"] == "CONTAINS" and e["source"] == "itunes:album:6773655341"
        ]
        self.assertEqual(len(contains), 16)
        self.assertEqual(len({e["target"] for e in contains}), 16)
        self.assertTrue(
            any(
                e["relation"] == "RELEASED"
                and e["source"] == "itunes:artist:1533293457"
                and e["target"] == "itunes:album:6773655341"
                for e in x["edges"]
            )
        )
        self.assertEqual(sum(n["type"] == "Album" for n in x["nodes"]), 320)


if __name__ == "__main__":
    unittest.main()
