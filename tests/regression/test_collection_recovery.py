import json
import unittest

from tests.recovered import recovered_root

from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.collection_recovery import (
    CollectionRecoveryRegistry,
    materialize_album,
    release_type_conflict,
    track_rows,
)


class CollectionRecoveryTests(unittest.TestCase):
    def test_exact_track_id_dedup_and_album_edges(self):
        graph = RebuildGraph("test-recovery")
        graph.node("Artist", "itunes:artist:1", "Singer", primary_role="performer")
        graph.node("Song", "itunes:song:10", "Existing", itunes_track_id="10")
        album = {
            "wrapperType": "collection",
            "collectionId": 20,
            "artistId": 1,
            "collectionName": "Test Album",
            "collectionType": "Album",
            "trackCount": 2,
            "collectionViewUrl": "https://music.apple.com/vn/album/test/20",
        }
        tracks = [
            {
                "wrapperType": "track",
                "kind": "song",
                "collectionId": 20,
                "artistId": 1,
                "trackId": tid,
                "trackName": str(tid),
                "trackViewUrl": f"https://music.apple.com/vn/album/test/20?i={tid}",
            }
            for tid in (10, 11)
        ]
        row = {"collection_id": "20", "artist_id": "1", "source_url": album["collectionViewUrl"]}
        result = materialize_album(
            graph, row, album, tracks, evidence_method="album_metadata_and_track_collection_id_crosscheck"
        )
        self.assertEqual(result, {"new_songs": 1, "reused_songs": 1, "contains_edges": 2})
        self.assertEqual(sum(n["type"] == "Song" for n in graph.nodes.values()), 2)
        self.assertEqual(sum(e["relation"] == "CONTAINS" for e in graph.edges.values()), 2)
        self.assertTrue(
            all(
                e["validation_status"] == "inferred_candidate"
                for e in graph.edges.values()
                if e["relation"] == "PERFORMED"
            )
        )
        self.assertTrue(graph.validate())

    def test_partial_tracklist_is_not_materialized(self):
        graph = RebuildGraph("test-recovery")
        graph.node("Artist", "itunes:artist:1", "Singer")
        album = {
            "collectionId": 20,
            "artistId": 1,
            "collectionName": "Test",
            "collectionType": "Album",
            "trackCount": 2,
        }
        row = {"collection_id": "20", "artist_id": "1", "source_url": "https://itunes.apple.com/lookup?id=20"}
        one = [{"wrapperType": "track", "kind": "song", "trackId": 10, "collectionId": 20}]
        with self.assertRaises(ValueError):
            materialize_album(graph, row, album, one, evidence_method="source_crosscheck")
        self.assertNotIn("itunes:album:20", graph.nodes)

    def test_known_album_artist_mismatch_is_rejected(self):
        graph = RebuildGraph("test-recovery")
        graph.node("Artist", "itunes:artist:2", "Other")
        album = {
            "collectionId": 20,
            "artistId": 2,
            "collectionName": "Same Title",
            "collectionType": "Album",
            "trackCount": 2,
        }
        tracks = [
            {"wrapperType": "track", "kind": "song", "trackId": i, "collectionId": 20, "artistId": 2}
            for i in (10, 11)
        ]
        row = {
            "collection_id": "20",
            "artist_id": "2",
            "expected_artist_id": "1",
            "source_url": "https://itunes.apple.com/lookup?id=20",
        }
        with self.assertRaises(ValueError):
            materialize_album(graph, row, album, tracks, evidence_method="source_crosscheck")

    def test_only_matching_collection_id_counts(self):
        records = [
            {"wrapperType": "track", "kind": "song", "trackId": 10, "collectionId": 20},
            {"wrapperType": "track", "kind": "song", "trackId": 11, "collectionId": 21},
            {"wrapperType": "track", "kind": "song", "trackId": 10, "collectionId": 20},
        ]
        self.assertEqual(list(track_rows(records, "20")), ["10"])

    def test_multi_track_single_title_is_reviewed(self):
        self.assertEqual(
            release_type_conflict({"collectionType": "Album", "collectionName": "Two Songs - Single"}),
            "release_type_conflict_multi_track_title_single",
        )
        self.assertEqual(
            release_type_conflict({"collectionType": "Album", "collectionName": "Two Songs - EP"}), ""
        )

    def test_genre_only_from_entity_metadata(self):
        graph = RebuildGraph("test-recovery")
        graph.node("Artist", "itunes:artist:1", "Singer", primary_role="performer")
        album = {
            "collectionId": 20,
            "artistId": 1,
            "collectionName": "Test Album",
            "collectionType": "Album",
            "trackCount": 2,
            "primaryGenreName": "R&B/Soul",
        }
        tracks = [
            {
                "wrapperType": "track",
                "kind": "song",
                "trackId": i,
                "collectionId": 20,
                "artistId": 1,
                "trackName": str(i),
                "primaryGenreName": "Pop" if i == 10 else None,
            }
            for i in (10, 11)
        ]
        row = {"collection_id": "20", "artist_id": "1", "source_url": "https://itunes.apple.com/lookup?id=20"}
        materialize_album(graph, row, album, tracks, evidence_method="source_crosscheck")
        self.assertIn("genre:r&b/soul", graph.nodes)
        self.assertIn("genre:pop", graph.nodes)
        genre_edges = [e for e in graph.edges.values() if e["relation"] == "HAS_GENRE"]
        self.assertEqual(len(genre_edges), 2)
        self.assertEqual({e["source"] for e in genre_edges}, {"itunes:album:20", "itunes:song:10"})

    def test_known_albums_from_actual_retained_source_records(self):
        root = recovered_root()
        if (
            not (root / "data/runs/v5-preview-001/state.json").exists()
            or not (root / "data/runs/vmg-rebuild-v1-002/preview.json").exists()
        ):
            self.skipTest("Local source records and snapshot unavailable")
        source = json.loads((root / "data/runs/v5-preview-001/state.json").read_text(encoding="utf-8"))
        baseline = json.loads(
            (root / "data/runs/vmg-rebuild-v1-002/preview.json").read_text(encoding="utf-8")
        )
        known = [
            {
                "collection_id": "6773655341",
                "artist_itunes_id": "1533293457",
                "artist_name": "RPT MCK",
                "title": "99%",
                "expected_track_count": "16",
                "source_url": "https://music.apple.com/vn/album/99/6773655341",
                "release_year": "2023",
            },
            {
                "collection_id": "1760429691",
                "artist_itunes_id": "1452734309",
                "artist_name": "Wxrdie",
                "title": "420ent.",
                "expected_track_count": "17",
                "source_url": "https://music.apple.com/vn/album/420ent/1760429691",
                "release_year": "2023",
            },
        ]
        registry = CollectionRecoveryRegistry(
            baseline["nodes"], source, {x["collection_id"] for x in known}, known
        )
        self.assertEqual(registry.rows["6773655341"]["observed_track_count"], 16)
        self.assertEqual(registry.rows["1760429691"]["observed_track_count"], 17)
        self.assertNotIn("6773655341", {str(x) for x in source["completed_collection_ids"]})
        self.assertNotIn("1760429691", {str(x) for x in source["completed_collection_ids"]})


if __name__ == "__main__":
    unittest.main()
