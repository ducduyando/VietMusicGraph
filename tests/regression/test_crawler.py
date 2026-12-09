import json
import unittest

from tests.recovered import recovered_root

from vietmusicgraph.ingestion.adapters.wikipedia import parse_page
from vietmusicgraph.ingestion.crawler import DualSeedBFS
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.competition import add_sayhi_stages, seasons_from_seeds
from vietmusicgraph.knowledge_graph.identity_resolution import CandidateRegistry
from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA


class FakeAdapter:
    def __init__(self):
        self.searches = []

    def search_artist(self, term):
        self.searches.append(term)
        return (
            [{"artistId": 12, "artistName": "Low G"}]
            if term == "Low G"
            else [{"artistId": 12, "artistName": "LowG"}, {"artistId": 14, "artistName": "LowG"}]
        )

    def lookup_artist_songs(self, aid, limit=200):
        return [
            {
                "wrapperType": "track",
                "kind": "song",
                "trackId": 10,
                "trackName": "Test",
                "artistId": 1,
                "trackCount": 1,
                "primaryGenreName": "Hip-Hop/Rap",
            },
            {
                "wrapperType": "track",
                "kind": "song",
                "trackId": 11,
                "trackName": "Wrong",
                "artistId": 99,
                "trackCount": 1,
            },
        ]

    def lookup_artist_albums(self, aid, limit=200):
        return [
            {
                "wrapperType": "collection",
                "collectionId": 20,
                "collectionName": "EP - EP",
                "artistId": 1,
                "trackCount": 2,
            },
            {
                "wrapperType": "collection",
                "collectionId": 21,
                "collectionName": "One - Single",
                "artistId": 1,
                "trackCount": 1,
            },
        ]

    def lookup_album(self, cid, limit=200):
        return [
            {
                "wrapperType": "track",
                "kind": "song",
                "trackId": i,
                "collectionId": 20,
                "artistId": 1,
                "trackName": str(i),
            }
            for i in (12, 13)
        ]


class RebuildTests(unittest.TestCase):
    def setUp(self):
        self.seeds = [
            {"name": "Singer", "itunes_artist_id": "1", "primary_role": "performer", "seed_id": "s1"},
            {"name": "Producer", "itunes_artist_id": "2", "primary_role": "producer", "seed_id": "s2"},
        ]
        self.registry = CandidateRegistry(self.seeds)
        self.graph = RebuildGraph("unit")
        self.bfs = DualSeedBFS(self.graph, self.registry, max_songs_per_turn=1)

    def test_fixed_role_and_genre_with_artist_id_gate(self):
        self.bfs._song(
            {
                "wrapperType": "track",
                "kind": "song",
                "trackId": 1,
                "trackName": "A",
                "artistId": 1,
                "primaryGenreName": "Hip-Hop/Rap",
            },
            depth=0,
        )
        self.bfs._song(
            {"wrapperType": "track", "kind": "song", "trackId": 2, "trackName": "B", "artistId": 2}, depth=0
        )
        self.bfs._song(
            {"wrapperType": "track", "kind": "song", "trackId": 3, "trackName": "C", "artistId": 99},
            depth=0,
            source_artist_id="1",
        )
        edges = list(self.graph.edges.values())
        self.assertEqual(
            {e["relation"] for e in edges}, {"PERFORMED", "PRODUCED", "HAS_GENRE", "CATALOG_ASSOCIATION"}
        )
        self.assertEqual(len([e for e in edges if e["relation"] == "PRODUCED"]), 1)
        self.assertTrue(
            all(
                e["validation_status"] == "inferred_candidate"
                for e in edges
                if e["relation"] in {"PRODUCED", "PERFORMED"}
            )
        )
        self.assertTrue(
            all(e["source"] != "itunes:artist:1" or e["target"] != "itunes:song:3" for e in edges)
        )

    def test_single_and_multitrack(self):
        self.bfs._artist_node("1", 0)
        fake = FakeAdapter()
        for album in fake.lookup_artist_albums("1"):
            self.bfs._album(album, "1", 0, fake)
        self.assertIn("itunes:album:20", self.graph.nodes)
        self.assertNotIn("itunes:album:21", self.graph.nodes)
        self.assertEqual(sum(e["relation"] == "CONTAINS" for e in self.graph.edges.values()), 2)

    def test_low_g_both_queries_and_dedupe(self):
        adapter = FakeAdapter()
        candidates = self.registry.low_g_candidates(adapter)
        self.assertEqual(adapter.searches, ["Low G", "LowG"])
        self.assertEqual({x["artistId"] for x in candidates}, {12, 14})
        self.assertIsNone(self.registry.resolve_name("Low G"))

    def test_checkpoint_stage_resume(self):
        adapter = FakeAdapter()
        self.bfs.enqueue("1")
        self.bfs.step(adapter)
        self.assertEqual(self.bfs.state["frontier"][0]["stage"], "albums")
        saved = json.loads(json.dumps(self.bfs.state))
        resumed = DualSeedBFS(self.graph, self.registry, state=saved, max_songs_per_turn=1)
        for _ in range(10):
            if not resumed.state["frontier"]:
                break
            resumed.step(adapter)
        self.assertEqual(resumed.state["visited_artist_ids"], ["1"])
        self.assertEqual(len([e for e in self.graph.edges.values() if e["relation"] == "PERFORMED"]), 3)
        self.assertTrue(self.graph.validate())

    def test_schema_exact(self):
        self.assertEqual(
            set(NODE_TYPES), {"Artist", "Song", "Album", "Collective", "Competition", "Genre", "Organization"}
        )
        self.assertEqual(len(SCHEMA), 20)
        self.assertNotIn("Event", NODE_TYPES)
        self.assertNotIn("VMGCatalogLink", SCHEMA)

    def test_cached_live_stage_integrates_without_event(self):
        root = recovered_root()
        source = None
        for path in (root / "data/discovery/wiki_v6").glob("*.json"):
            row = json.loads(path.read_text(encoding="utf-8"))
            if (
                row.get("params", {}).get("page") == 'Anh trai "say hi" (mùa 1)'
                and row["params"].get("action") == "parse"
            ):
                source = parse_page(row["response"])
                break
        if source is None:
            self.skipTest("MediaWiki cache unavailable")
        season = seasons_from_seeds(
            [
                {
                    "enabled": "true",
                    "series_name": "Anh Trai Say Hi",
                    "season": "1",
                    "year": "2024",
                    "wikidata_qid": "Q126485633",
                }
            ]
        )[0]
        from vietmusicgraph.knowledge_graph.competition import _competition_node

        _competition_node(self.graph, season, source.source_url)
        stats = add_sayhi_stages(self.graph, self.registry, source, season)
        self.assertEqual(stats["stages"], 5)
        self.assertGreater(stats["songs"], 0)
        self.assertGreater(stats["lineup_edges"], 0)
        self.assertTrue(self.graph.validate())


if __name__ == "__main__":
    unittest.main()
