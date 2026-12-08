import csv
import json
import unittest
from pathlib import Path

from tests.recovered import recovered_root

from vietmusicgraph.ingestion.adapters.competition import (
    cached_page,
    extract_program_candidates,
    page_matches_season,
)
from vietmusicgraph.ingestion.adapters.itunes import PriorityStorefrontAdapter
from vietmusicgraph.ingestion.adapters.wikipedia import WikiPage
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.identity_resolution import CandidateRegistry
from vietmusicgraph.knowledge_graph.programs import add_program_candidates


class CompetitionV14Tests(unittest.TestCase):
    def test_user_locked_ids_are_in_seed_registry(self):
        root = Path(__file__).resolve().parents[2]
        with (root / "configs/artist_seeds.csv").open(encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        ids = {r["name"]: r["itunes_artist_id"] for r in rows}
        self.assertEqual("1537153447", ids["Low G"])
        self.assertEqual("151975111", ids["Shiki"])

    def test_cast_stage_and_lineup_require_explicit_columns(self):
        html = """<h2>Danh sách "anh trai"</h2><table>
        <tr><th>Anh trai</th><th>Nghề nghiệp</th></tr>
        <tr><td><a href="/wiki/Ca_sĩ_A" title="Ca sĩ A">A</a></td><td>Ca sĩ</td></tr></table>
        <h3>Live Stage 1</h3><table>
        <tr><th>Bài hát biểu diễn</th><th>Thành viên</th><th>Đội</th></tr>
        <tr><td>"Bài Một"</td><td><a href="/wiki/Ca_sĩ_A" title="Ca sĩ A">A</a></td><td>Đội A</td></tr>
        </table>"""
        page = WikiPage(
            1, 'Anh trai "say hi" (mùa 2)', 9, html, "https://vi.wikipedia.org/w/index.php?oldid=9"
        )
        parsed = extract_program_candidates(page, series_name="Anh Trai Say Hi", season=2)
        self.assertEqual(1, len(parsed["cast"]))
        self.assertEqual(1, len(parsed["performances"]))
        graph = RebuildGraph("test")
        registry = CandidateRegistry([])
        seed = {
            "series_name": "Anh Trai Say Hi",
            "season": "2",
            "year": "2025",
            "source_url": "https://vi.wikipedia.org/wiki/Anh_trai",
        }
        stats, review, status = add_program_candidates(graph, registry, seed, parsed)
        self.assertEqual("materialized_source_candidates", status)
        self.assertEqual(1, sum(n["type"] == "Competition" for n in graph.nodes.values()))
        self.assertEqual(1, sum(n["type"] == "Album" for n in graph.nodes.values()))
        self.assertEqual(1, sum(n["type"] == "Song" for n in graph.nodes.values()))
        self.assertEqual(1, sum(e["relation"] == "PERFORMED" for e in graph.edges.values()))
        self.assertEqual(1, sum(e["relation"] == "CONTESTANT_IN" for e in graph.edges.values()))
        self.assertEqual(1, sum(e["relation"] == "AFFILIATED_WITH" for e in graph.edges.values()))
        self.assertTrue(graph.validate())

    def test_cached_sayhi_cast_excludes_legend(self):
        root = recovered_root() / "data/discovery/wiki_v6"
        for path in root.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("params", {}).get("page") == 'Anh trai "say hi" (mùa 1)':
                from vietmusicgraph.ingestion.adapters.wikipedia import parse_page

                parsed = extract_program_candidates(
                    parse_page(data["response"]), series_name="Anh Trai Say Hi", season=1
                )
                self.assertEqual(30, len(parsed["cast"]))
                self.assertGreater(len(parsed["performances"]), 0)
                return
        self.skipTest("Cached MediaWiki revision absent")

    def test_season_redirect_must_not_create_wrong_competition(self):
        page = WikiPage(
            1, 'Anh trai "say hi"', 9, "<p>Series</p>", "https://vi.wikipedia.org/w/index.php?oldid=9"
        )
        self.assertFalse(page_matches_season(page, {"season": "2"}))
        page.title = 'Anh trai "say hi" (mùa 2)'
        self.assertTrue(page_matches_season(page, {"season": "2"}))

    def test_user_locked_profile_can_fallback_to_us_storefront(self):
        class Delegate:
            def __init__(self):
                self.calls = []

            def lookup_artist_songs(self, aid, *, limit, country):
                self.calls.append((aid, country))
                return [{"wrapperType": "track", "trackId": 1}] if country == "US" else []

        delegate = Delegate()
        adapter = PriorityStorefrontAdapter(delegate, {"1537153447"})
        self.assertEqual(1, len(adapter.lookup_artist_songs("1537153447")))
        self.assertEqual([("1537153447", "VN"), ("1537153447", "US")], delegate.calls)

    def test_cached_king_bracket_resolves_wxrdie_candidate(self):
        page = cached_page(
            "Thế giới Rap - King of Rap (mùa 1)",
            "vi",
            [recovered_root() / "data/discovery/wiki_v14" / "vi"],
        )
        if page is None:
            self.skipTest("King of Rap cache absent")
        parsed = extract_program_candidates(page, series_name="King of Rap", season=1)
        self.assertTrue(any(x["name"] == "Wxrdie" for x in parsed["cast"]))

    def test_large_layout_table_does_not_abort_enwiki_parser(self):
        page = cached_page(
            "Call Me by Fire Vietnam season 2",
            "en",
            [recovered_root() / "data/discovery/wiki_v14" / "en"],
        )
        if page is None:
            self.skipTest("English page cache absent")
        parsed = extract_program_candidates(page, series_name="Anh Trai Vượt Ngàn Chông Gai", season=2)
        self.assertIn("cast", parsed)
        self.assertIn("performances", parsed)

    def test_band_link_cannot_identify_an_individual_artist(self):
        graph = RebuildGraph("test")
        facts = {
            "cast": [
                {
                    "name": "Soloist",
                    "wiki_title": "A Band (ban nhạc)",
                    "source_url": "https://vi.wikipedia.org/w/index.php?oldid=9",
                    "source_record": "pageid:1:revid:9:table:1:row:2",
                    "evidence": "Soloist in contestant column",
                }
            ],
            "performances": [],
            "pageid": 1,
            "revid": 9,
            "source_url": "https://vi.wikipedia.org/w/index.php?oldid=9",
        }
        seed = {
            "series_name": "Anh Trai Vượt Ngàn Chông Gai",
            "season": "1",
            "year": "2024",
            "source_url": "https://vi.wikipedia.org/wiki/example",
        }
        stats, review, status = add_program_candidates(graph, CandidateRegistry([]), seed, facts)
        self.assertEqual("no_identity_resolved_from_source", status)
        self.assertEqual(0, len(graph.nodes))
        self.assertTrue(any(x["reason"] == "linked_page_is_collective_not_person" for x in review))


if __name__ == "__main__":
    unittest.main()
