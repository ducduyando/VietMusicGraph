import unittest

from vietmusicgraph.knowledge_graph.atlas_wikipedia import projection
from vietmusicgraph.preprocessing.atlas_wiki import profile
from vietmusicgraph.workflows.atlas_expand import matches, names
from vietmusicgraph.ingestion.adapters.atlas_catalog import candidates


class AtlasExpansion(unittest.TestCase):
    def test_infobox_and_attribution(self):
        text = """{{Thông tin nhân vật
| năm hoạt động = 2009–nay
| nơi sinh = [[Hà Nội]]
| thể loại = {{hlist|[[V-pop]]|[[ballad]]}}
}}
== Tiểu sử ==
| dòng nhạc = Disco"""
        page = dict(
            title="A",
            pageid=1,
            revisions=[dict(revid=9, slots={"main": {"content": text}})],
            thumbnail={"source": "https://other.example/commons/a.jpg"},
        )
        fields, genres, _ = profile(page)
        self.assertEqual(set(genres), {"Ballad", "V-pop"})
        self.assertIn("Nơi sinh · Hà Nội", fields["profile_facts"])
        self.assertTrue(fields["wiki_revision"].endswith("oldid=9"))
        self.assertNotIn("wiki_image", fields)

    def test_match_requires_different_titles(self):
        self.assertEqual(matches(["Một giấc mơ", "Mot Giac Mo", "Yêu"], "Một giấc mơ! Yêu."), ["mot giac mo"])
        self.assertEqual(matches(["Một giấc mơ"], "Một giấc mộng"), [])

    def test_credit_parsing(self):
        self.assertEqual(
            names(dict(artistName="A, B & C", trackName="T (feat. D)")),
            [(x, "PERFORMED") for x in "abc"] + [("d", "FEATURED_ON")],
        )

    def test_bfs_distinct_records(self):
        row = dict(artistName="X", trackId=1, artistId=8, kind="song")
        self.assertFalse(candidates([row, row], set()))
        self.assertEqual(candidates([row, dict(row, trackId=2)], set()), [8])
        self.assertFalse(candidates([row, dict(row, trackId=2)], {8}))

    def test_projection_drops_pending_records(self):
        nodes = [
            dict(
                id="itunes:artist:1",
                name="A",
                type="Artist",
                itunes_artist_id="1",
                aliases=["B", "C"],
                wiki_aliases=["B"],
            ),
            dict(id="b", type="Song", name="B"),
        ]
        e = dict(
            source=nodes[0]["id"],
            target="b",
            edge_id="e",
            source_url="https://vi.wikipedia.org/wiki/A",
            storage_rights="CC-BY-SA_attribution_required",
        )
        data = projection(
            dict(nodes=nodes, edges=[e, dict(e, storage_rights="pending")], run_id="x", scope="test")
        )
        self.assertEqual(len(data["edges"]), 1)
        self.assertNotIn("itunes", str(data))
        self.assertEqual(data["nodes"][0]["aliases"], ["B"])
        self.assertEqual(data["edges"][0]["source"], data["nodes"][0]["id"])
