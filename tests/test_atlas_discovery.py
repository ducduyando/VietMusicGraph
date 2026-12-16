from unittest import TestCase
from unittest.mock import patch

from app.backend.views import SnapshotView, network_overview, recent_songs


class DiscoveryTests(TestCase):
    def test_recent_songs_skip_missing_future_and_deduplicate(self):
        entries = [
            {"node": {"name": name, "release_date": day, "id": str(i)}}
            for i, (name, day) in enumerate(
                [
                    ("A", "2018-01-01"),
                    ("B", "2020-01-02"),
                    ("A", "2023-01-02T00:00:00Z"),
                    ("C", None),
                    ("D", "2999-01-01"),
                    ("E", "invalid"),
                ]
            )
        ]
        entries[2]["node"]["itunes_track_id"] = "123"
        songs = recent_songs(entries)
        self.assertEqual([s["id"] for s in songs], ["2", "1"])
        self.assertEqual(songs[0]["itunes_track_id"], "123")

    @patch("app.backend.views.network_rows", return_value=({}, None))
    @patch("app.backend.views.projection_edges", return_value=None)
    @patch("app.backend.views._legacy_projection")
    def test_overview_only_uses_matching_snapshot(self, legacy, projected, metrics):
        nodes = {n: {"name": n, "type": "Artist"} for n in "ABC"}
        nodes["S"] = {"name": "Song", "type": "Song"}
        view = SnapshotView("G0", {"id": "test"}, nodes, [], [], {})
        legacy.return_value = {
            "snapshot_id": "old",
            "edges": [{"source": "A", "target": "B", "product_ids": ["S"]}],
        }
        self.assertFalse(network_overview(view, "working", "music_credit")["edges"])
        legacy.return_value["snapshot_id"] = "test"
        result = network_overview(view, "working", "music_credit")
        self.assertEqual(result["products"], {"S": "Song"})
        self.assertEqual(len(result["nodes"]), 3)
        self.assertEqual(len(result["edges"]), 1)
