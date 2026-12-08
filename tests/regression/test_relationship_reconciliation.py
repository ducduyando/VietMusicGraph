"""Regression checks for V1.2 source-bound graph reconciliation."""

import json
import unittest

from tests.recovered import recovered_root

from vietmusicgraph.ingestion.adapters.wikipedia import WikiPage
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.relationship_reconciliation import (
    album_audit,
    backfill_album_edges,
    reconcile_rap_teams,
)


class ReconciliationTests(unittest.TestCase):
    def test_album_backfill_requires_exact_ids(self):
        g = RebuildGraph("test")
        g.node("Artist", "itunes:artist:1", "Singer")
        g.node(
            "Album", "itunes:album:2", "EP", album_type="ep", itunes_collection_id="2", declared_track_count=2
        )
        for sid in ("3", "4"):
            g.node("Song", "itunes:song:" + sid, sid, itunes_track_id=sid)
        records = [
            {"wrapperType": "collection", "collectionId": 2, "artistId": 1, "trackCount": 2},
            {"wrapperType": "track", "kind": "song", "collectionId": 2, "trackId": 3},
            {"wrapperType": "track", "kind": "song", "collectionId": 2, "trackId": 4},
            {"wrapperType": "track", "kind": "song", "collectionId": 99, "trackId": 4},
        ]
        audit, missing, meta, tracks = album_audit(g, records)
        self.assertEqual(len(missing), 3)
        self.assertEqual(backfill_album_edges(g, audit, meta, tracks), {"RELEASED": 1, "CONTAINS": 2})
        audit2, _, meta2, tracks2 = album_audit(g, records)
        self.assertEqual(backfill_album_edges(g, audit2, meta2, tracks2), {})
        self.assertTrue(g.validate())

    def test_rap_team_grid_and_existing_identity(self):
        g = RebuildGraph("test")
        cid = "wikidata:competition:Q101244687"
        g.node("Competition", cid, "Rap Việt mùa 1", series_name="Rap Việt", season=1)
        g.node("Artist", "itunes:artist:384038714", "Karik", itunes_artist_id="384038714")
        g.node(
            "Artist",
            "itunes:artist:1533293457",
            "RPT MCK",
            itunes_artist_id="1533293457",
            aliases="MCK",
            wikipedia_url="https://vi.wikipedia.org/wiki/MCK",
        )
        g.edge(
            "itunes:artist:384038714",
            "COACH_IN",
            cid,
            source_url="https://example.org",
            source_record="r",
            evidence="coach",
            attribution_method="table",
            validation_status="source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required",
            competition_id=cid,
        )
        html = '<h2>Các mùa phát sóng</h2><h3>Mùa 1</h3><table><tr><th rowspan="2" colspan="2">Các vòng thi</th><th>Đội Karik</th><th>Đội Wowy</th><th>Đội Binz</th></tr><tr><th colspan="3">Đội hình</th></tr><tr><td colspan="2">Vòng chinh phục</td><td>GDucky, <a title="MCK" href="/wiki/MCK">MCK</a></td><td></td><td></td></tr></table>'
        page = WikiPage(1, "Rap Việt", 2, html, "https://vi.wikipedia.org/w/index.php?oldid=2")
        stats, review = reconcile_rap_teams(g, page)
        self.assertEqual(stats["members_resolved"], 2)
        self.assertEqual(review, [])
        self.assertEqual(
            len([n for n in g.nodes.values() if n["type"] == "Artist" and n["name"] == "RPT MCK"]), 1
        )
        self.assertEqual(len([e for e in g.edges.values() if e["relation"] == "COACHED_BY"]), 2)
        self.assertTrue(g.validate())

    def test_retained_v11_albums_and_karik_source(self):
        root = recovered_root()
        path = root / "data/runs/vmg-recovery-v1.1-001/preview.json"
        if not path.exists():
            self.skipTest("V1.1 preview unavailable")
        raw = json.loads(path.read_text(encoding="utf-8"))
        g = RebuildGraph("test")
        g.nodes = {n["id"]: n for n in raw["nodes"]}
        g.edges = {
            (
                e["source"],
                e["relation"],
                e["target"],
                e.get("stage_scope") or e.get("competition_id") or "",
            ): e
            for e in raw["edges"]
        }
        for n in g.nodes.values():
            n["run_id"] = "test"
        for e in g.edges.values():
            e["run_id"] = "test"
        rows, _, _, _ = album_audit(g)
        self.assertEqual(
            sum(r["missing_released"] for r in rows if r["album_type"] != "competition_stage"), 0
        )
        self.assertEqual(sum(r["missing_contains"] for r in rows), 0)
        from vietmusicgraph.ingestion.adapters.competition import cached_page

        page = cached_page("Rap Việt", "vi", [root / "data/discovery/wiki_v6"])
        self.assertIsNotNone(page)
        stats, review = reconcile_rap_teams(g, page)
        self.assertGreaterEqual(stats["members_resolved"], 100)
        team = next(
            n
            for n in g.nodes.values()
            if n["type"] == "Collective" and n["name"] == "Team Karik" and n.get("season") == 1
        )
        people = {
            g.nodes[e["source"]]["name"]
            for e in g.edges.values()
            if e["relation"] == "AFFILIATED_WITH" and e["target"] == team["id"]
        }
        self.assertTrue(
            {"RPT MCK", "GDucky", "Tez", "Yang", "Nul", "Yuno Bigboi", "Hydra", "Gill", "Duy Andy", "Karik"}
            <= people
        )
        self.assertTrue(g.validate())


if __name__ == "__main__":
    unittest.main()
