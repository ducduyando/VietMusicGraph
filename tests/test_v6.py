import tempfile
import unittest
from pathlib import Path

from vietmusicgraph.competition_v6 import CompetitionEnrichmentAdapter, Season, parse_rap_overview, parse_sayhi_season
from vietmusicgraph.roles_v6 import audit_catalog_credits, add_role_credit, load_role_priors, roles_from_occupation_text
from vietmusicgraph.v6_pipeline import V6Preview
from vietmusicgraph.producer_bfs_v6 import producer_paths
from vietmusicgraph.wikipedia import WikiPage
from vietmusicgraph.wiki_adapter import WikipediaWikidataAdapter


def page(html):
    return WikiPage(11, "Test", 22, html, "https://vi.wikipedia.org/w/index.php?oldid=22")


RAP = Season("Q101244687", "Rap Việt", 1, 2020, "Rap Việt (mùa 1)", "Rap Việt (mùa 1)", [], 123)
SAYHI = Season("Q126485633", "Anh Trai Say Hi", 1, 2024,
               'Anh trai "say hi" (mùa 1)', 'Anh trai "say hi" (mùa 1)', [], 456)


class FakeWiki:
    def wikipedia_candidates(self, title):
        return [{"title": title, "pageid": 99 if title == "Artist A" else 100,
                 "url": "https://vi.wikipedia.org/wiki/Artist_A",
                 "wikidata_qid": "Q100" if title == "Artist A" else "Q200",
                 "disambiguation": False}]

    def get_wikidata_entity(self, qid):
        artist_id = "101" if qid == "Q100" else "202"
        return {"id": qid, "claims": {
            "P31": [{"mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": "Q5"}}}}],
            "P2850": [{"mainsnak": {"snaktype": "value", "datavalue": {"value": artist_id}}}],
        }}


class V6Tests(unittest.TestCase):
    def test_wikidata_entity_cache_survives_restart(self):
        class HTTP:
            retries = 0

            def __init__(self):
                self.calls = 0

            def json(self, method, url, **kwargs):
                self.calls += 1
                return {"entities": {"Q98073778": {"id": "Q98073778", "lastrevid": 123,
                                                     "claims": {}}}}

        with tempfile.TemporaryDirectory() as tmp:
            first = HTTP()
            self.assertEqual(WikipediaWikidataAdapter(http=first, cache_dir=tmp).get_wikidata_entity(
                "Q98073778")["lastrevid"], 123)
            second = HTTP()
            adapter = WikipediaWikidataAdapter(http=second, cache_dir=tmp)
            self.assertEqual(adapter.get_wikidata_entity("Q98073778")["lastrevid"], 123)
            self.assertEqual(first.calls, 1)
            self.assertEqual(second.calls, 0)
            self.assertEqual(adapter.wikidata_cache_hits, 1)

    def test_wikidata_entity_requests_revision_info(self):
        class HTTP:
            retries = 0

            def json(self, method, url, **kwargs):
                self.params = kwargs["params"]
                return {"entities": {"Q98073778": {"id": "Q98073778", "lastrevid": 123,
                                                     "claims": {}}}}

        http = HTTP()
        entity = WikipediaWikidataAdapter(http=http).get_wikidata_entity("Q98073778")
        self.assertEqual(entity["lastrevid"], 123)
        self.assertIn("info", http.params["props"].split("|"))

    def base(self):
        nodes = [{"id": "itunes:artist:101", "type": "Artist", "name": "Artist A",
                  "source_url": "https://itunes.apple.com/artist/101", "source_system": "itunes",
                  "validation_status": "catalog_candidate"},
                 {"id": "itunes:song:303", "type": "Song", "name": "Song",
                  "source_url": "https://itunes.apple.com/song/303", "source_system": "itunes",
                  "validation_status": "catalog_candidate"}]
        edges = [{"source": "itunes:artist:101", "target": "itunes:song:303",
                  "relation": "PERFORMED", "source_url": "https://itunes.apple.com/song/303",
                  "source_system": "itunes", "source_record": "artistId=101",
                  "evidence": "Explicit track artistId=101", "validation_status": "catalog_candidate"}]
        return {"run_id": "v5-test", "nodes": nodes, "edges": edges}

    def test_catalog_artist_never_becomes_performed_or_produced(self):
        graph = V6Preview(self.base(), {}, max_nodes=5)
        self.assertEqual(len(graph.edges), 0)
        self.assertEqual(graph.role_audit["PERFORMED_downgraded"], 1)
        self.assertEqual(graph.catalog_associations[0]["role_status"], "unresolved")
        self.assertEqual(graph.metrics("offline")["role_verified_PRODUCED"], 0)

    def test_role_prior_does_not_assign_song_credit_and_hybrid_can_have_both_with_proof(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roles.csv"
            path.write_text("name,primary_role,secondary_roles,source_system,validation_status\nArtist A,hybrid,producer|singer,user,prior\n")
            graph = V6Preview(self.base(), load_role_priors(path), max_nodes=5)
        self.assertEqual(graph.nodes["itunes:artist:101"]["primary_role"], "hybrid")
        self.assertEqual(len(graph.edges), 0)
        edges = list(graph.edges.values())
        nodes = self.base()["nodes"]
        add_role_credit(edges, nodes, artist_id="itunes:artist:101", song_id="itunes:song:303",
                        relation="PERFORMED", role_evidence="Explicit vocal performance credit",
                        source_url="https://example.org/credit", source_system="official",
                        source_record="track:303:performer", recording_id="itunes:song:303")
        add_role_credit(edges, nodes, artist_id="itunes:artist:101", song_id="itunes:song:303",
                        relation="PRODUCED", role_evidence="Explicit producer credit",
                        source_url="https://example.org/credit", source_system="official",
                        source_record="track:303:producer", recording_id="itunes:song:303")
        self.assertEqual({e["relation"] for e in edges}, {"PERFORMED", "PRODUCED"})
        with self.assertRaises(ValueError):
            add_role_credit(edges, nodes, artist_id="itunes:artist:101", song_id="itunes:song:303",
                            relation="SONGWRITER_OF", role_evidence="composer of work",
                            source_url="https://example.org/work", source_system="official",
                            source_record="work:99", recording_id="work:99")

    def test_occupation_text_is_prior_only(self):
        self.assertEqual(roles_from_occupation_text("Rapper/Ca sĩ/Nhà sản xuất âm nhạc"),
                         ("rapper", ["singer", "producer"]))

    def test_rap_tables_do_not_confuse_support_dj_with_judge(self):
        html = '''<h2>Các thí sinh bước vào trận chung kết</h2><h3>Mùa 1</h3>
        <table class="wikitable"><tr><th>Thứ hạng</th><th>Thí sinh</th><th>Huấn luyện viên</th><th>Kết quả</th></tr>
        <tr><th>1</th><td><a href="/wiki/Artist_A" title="Artist A">Artist A</a></td>
        <td><a href="/wiki/Coach" title="Coach">Coach</a></td><td>Quán quân</td></tr></table>
        <h3>Huấn luyện viên</h3><table><tr><th>Tên</th><th>1</th><th>2</th><th>3</th><th>4</th></tr>
        <tr><td><a href="/wiki/Coach" title="Coach">Coach</a></td><td>✔️</td><td>✖</td><td>✖</td><td>✖</td></tr></table>
        <h3>Giám khảo</h3><table><tr><th>Tên</th><th>1</th><th>2</th><th>3</th><th>4</th></tr>
        <tr><td><a href="/wiki/Judge" title="Judge">Judge</a></td><td>✔️</td><td>✖</td><td>✖</td><td>✖</td></tr></table>
        <h3>Người hỗ trợ</h3><table><tr><td>DJ Someone</td><td>DJ</td></tr></table>'''
        review = []
        facts = parse_rap_overview(page(html), [RAP], review_rows=review)
        self.assertEqual({f["relation"] for f in facts},
                         {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN", "COACHED_BY"})
        self.assertFalse(any(f["artist_name"] == "DJ Someone" for f in facts))

    def test_rap_rowspan_preserves_rank_and_coach_but_colspan_is_review_only(self):
        html = '''<h2>Các thí sinh bước vào trận chung kết</h2><h3>Mùa 1</h3>
        <table><tr><th>Thứ hạng</th><th>Thí sinh</th><th>Huấn luyện viên</th><th>Kết quả</th></tr>
        <tr><th rowspan="2">3-4</th><td><a href="/wiki/One" title="One">One</a></td>
        <td rowspan="2"><a href="/wiki/Coach" title="Coach">Coach</a></td><td>Top 4</td></tr>
        <tr><td><a href="/wiki/Two" title="Two">Two</a></td><td>Top 4</td></tr>
        <tr><th>5</th><td colspan="2"><a href="/wiki/Merged" title="Merged">Merged</a></td><td>Review</td></tr>
        </table>'''
        review = []
        facts = parse_rap_overview(page(html), [RAP], review_rows=review)
        self.assertEqual([f["artist_name"] for f in facts if f["relation"] == "CONTESTANT_IN"],
                         ["One", "Two"])
        self.assertEqual([f["artist_name"] for f in facts if f["relation"] == "COACHED_BY"],
                         ["One", "Two"])
        self.assertTrue(all(f["coach_name"] == "Coach" for f in facts if f["relation"] == "COACHED_BY"))
        self.assertEqual([row["name"] for row in review], ["Merged"])

    def test_sayhi_list_excludes_guests(self):
        html = '''<h2>Danh sách "anh trai"</h2><table class="wikitable">
        <tr><th>Anh trai</th><th>Nghề nghiệp</th><th>Năm sinh</th><th>Kết quả</th></tr>
        <tr><td><a href="/wiki/Artist_A" title="Artist A">Artist A</a></td><td>Rapper/Ca sĩ</td><td>2000</td><td>Top 5</td></tr></table>
        <h2>Khách mời</h2><table><tr><th>Tên</th></tr><tr><td>Guest</td></tr></table>'''
        facts = parse_sayhi_season(page(html), SAYHI)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["relation"], "CONTESTANT_IN")
        self.assertEqual(facts[0]["artist_name"], "Artist A")

    def test_mediawiki_heading_wrapper(self):
        html = '''<div class="mw-heading mw-heading2"><h2>Danh sách "anh trai"</h2></div>
        <table><tr><th>Anh trai</th><th>Nghề nghiệp</th></tr>
        <tr><td><a href="/wiki/Artist_A" title="Artist A">Artist A</a></td><td>Ca sĩ</td></tr></table>
        <div class="mw-heading mw-heading2"><h2>Khách mời</h2></div>'''
        self.assertEqual(len(parse_sayhi_season(page(html), SAYHI)), 1)

    def test_external_id_merges_and_budget(self):
        graph = V6Preview(self.base(), {}, max_nodes=3)
        graph.add_seasons([RAP])
        fact = {"competition_id": RAP.id, "relation": "CONTESTANT_IN", "artist_name": "Artist A",
                "artist_wikipedia_title": "Artist A", "occupation_text": "Rapper",
                "source_system": "wikipedia", "source_url": "https://vi.wikipedia.org/w/index.php?oldid=22",
                "source_record": "table:1:row:1", "evidence": "Artist A listed in contestant table"}
        graph.add_facts([fact], FakeWiki())
        self.assertEqual(graph.merge_count, 1)
        self.assertEqual(len(graph.nodes), 2)
        self.assertIn(("itunes:artist:101", "CONTESTANT_IN", RAP.id), graph.edges)
        self.assertEqual(graph.nodes["itunes:artist:101"]["primary_role"], "rapper")
        graph.add_seasons([SAYHI, Season("Q3", "Other", 1, 2025, "Other", None, [], 7)])
        self.assertLessEqual(len(graph.nodes), 3)
        self.assertEqual(graph.node_budget_rejections, 1)
        graph.validate()

    def test_new_wikidata_artist_enters_bfs_queue_without_name_only_merge(self):
        graph = V6Preview(self.base(), {}, max_nodes=5)
        graph.add_seasons([RAP])
        fact = {"competition_id": RAP.id, "relation": "JUDGE_IN", "artist_name": "Artist B",
                "artist_wikipedia_title": "Artist B", "occupation_text": None,
                "source_system": "wikipedia", "source_url": "https://vi.wikipedia.org/w/index.php?oldid=22",
                "source_record": "table:judge:row:1", "evidence": "Artist B marked as judge in season 1"}
        graph.add_facts([fact], FakeWiki())
        self.assertIn("itunes:artist:202", graph.nodes)
        self.assertEqual(graph.bfs_queue[0]["artist_id"], "202")
        self.assertEqual(len(graph.nodes), 3)
        self.assertIn(("itunes:artist:202", "JUDGE_IN", RAP.id), graph.edges)

    def test_producer_bfs_requires_verified_roles_and_creates_no_edges(self):
        nodes = [{"id": x, "type": "Artist"} for x in ("artist:seed", "artist:producer", "artist:other")]
        nodes += [{"id": x, "type": "Song"} for x in ("song:first", "song:second")]
        edges = [
            {"source": "artist:seed", "target": "song:first", "relation": "PERFORMED", "validation_status": "role_verified"},
            {"source": "artist:producer", "target": "song:first", "relation": "PRODUCED", "validation_status": "role_verified"},
            {"source": "artist:producer", "target": "song:second", "relation": "PRODUCED", "validation_status": "role_verified"},
            {"source": "artist:other", "target": "song:second", "relation": "PERFORMED", "validation_status": "role_verified"},
        ]
        before = list(edges)
        paths = producer_paths(nodes, edges, ["artist:seed"])
        self.assertEqual(paths[0]["path"],
                         "artist:seed → song:first → artist:producer → song:second → artist:other")
        self.assertEqual(edges, before)
        edges[2]["validation_status"] = "catalog_association_unresolved"
        self.assertEqual(producer_paths(nodes, edges, ["artist:seed"]), [])

    def test_competition_adapter_uses_season_qids_not_series_node(self):
        class Source:
            def get_wikidata_entity(self, qid):
                def claim(value):
                    return {"mainsnak": {"snaktype": "value", "datavalue": {"value": value}}}
                if qid == "Q98073778":
                    return {"id": qid, "claims": {"P527": [claim({"id": "Q101244687"})]}}
                if qid == "Q101244687":
                    return {"id": qid, "lastrevid": 3, "claims": {"P179": [claim({"id": "Q98073778"})], "P1545": [claim("1")]},
                            "labels": {"vi": {"value": "Rap Việt mùa 1"}}, "sitelinks": {"viwiki": {"title": "Rap Việt (mùa 1)"}}}
                if qid == "Qseason2":
                    return {"id": qid, "lastrevid": 5,
                            "claims": {"P179": [claim({"id": "QseriesSayHi"})], "P1545": [claim("2")]},
                            "labels": {"vi": {"value": 'Anh trai "say hi" mùa 2'}},
                            "sitelinks": {"viwiki": {"title": 'Anh trai "say hi" (mùa 2)'}}}
                return {"id": qid, "lastrevid": 4,
                        "claims": {"P1545": [claim("1")], "P179": [claim({"id": "QseriesSayHi"})],
                                   "P156": [claim({"id": "Qseason2"})]},
                        "labels": {"vi": {"value": 'Anh trai "say hi" mùa 1'}},
                        "sitelinks": {"viwiki": {"title": 'Anh trai "say hi" (mùa 1)'}}}

            def get_wikipedia_page(self, title):
                return page('<h2>Danh sách "anh trai"</h2><table><tr><th>Anh trai</th><th>Nghề nghiệp</th></tr>'
                            '<tr><td><a href="/wiki/Artist_A" title="Artist A">Artist A</a></td><td>Ca sĩ</td></tr></table>')

        seasons, facts = CompetitionEnrichmentAdapter(Source()).fetch()
        self.assertEqual({s.id for s in seasons}, {RAP.id, SAYHI.id, "wikidata:competition:Qseason2"})
        self.assertEqual(len(facts), 2)
        self.assertEqual({f["competition_id"] for f in facts}, {SAYHI.id, "wikidata:competition:Qseason2"})


if __name__ == "__main__":
    unittest.main()
