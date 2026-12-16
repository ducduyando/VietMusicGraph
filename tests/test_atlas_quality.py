import unittest

from vietmusicgraph.preprocessing.atlas_quality import clean


def node(i, name, kind="Artist", **extra):
    return dict(id=i, type=kind, name=name, source_urls=[], **extra)


def edge(s, t, relation="PERFORMED"):
    return dict(
        source=s,
        target=t,
        relation=relation,
        source_url="https://music.apple.com/vn/test",
        validation_status="source_supported_candidate",
    )


class TestAtlasQuality(unittest.TestCase):
    def setUp(self):
        self.policy = dict(parent="old", merges=[], hold={}, untrusted={}, mixed={})
        self.graph = dict(
            run_id="old",
            nodes=[
                node("a", "A", itunes_artist_id="1"),
                node("b", "A"),
                node("s1", "S1", "Competition"),
                node("s2", "S2", "Competition"),
            ],
            edges=[edge("a", "s1", "CONTESTANT_IN"), edge("b", "s2", "CONTESTANT_IN")],
        )

    def build(self):
        return clean(self.graph, self.policy, "new", {})

    def test_no_automatic_merge_and_no_mutation(self):
        graph, audit = self.build()
        self.assertEqual(len(graph["nodes"]), 4)
        self.assertFalse(audit["merged"])
        self.assertEqual(audit["collisions"], [["a", "b"]])
        self.assertNotIn("run_id", self.graph["nodes"][0])

    def test_explicit_merge_transfers_both_seasons_and_credits(self):
        self.policy["merges"] = [dict(ids=["a", "b"], names=["A", "A"])]
        self.graph["nodes"].append(node("s", "Bài", "Song", itunes_track_id="22"))
        self.graph["edges"].extend([edge("a", "s"), edge("b", "s")])
        graph, audit = self.build()
        self.assertEqual(audit["merged"], {"b": "a"})
        self.assertEqual({e["source"] for e in graph["edges"]}, {"a"})
        self.assertEqual(len(graph["edges"]), 3)
        self.graph["nodes"][1]["itunes_artist_id"] = "2"
        with self.assertRaises(ValueError):
            self.build()

    def test_misattributed_catalog_does_not_delete_contestant_or_stage_track(self):
        self.policy["untrusted"] = {"1": "A"}
        self.graph["nodes"].extend(
            [
                node("t", "Track", "Song", itunes_track_id="20"),
                node("u", "Show", "Song", itunes_track_id="21"),
                node("al", "Episode", "Album"),
            ]
        )
        self.graph["edges"].extend(
            [edge("a", "t"), edge("a", "u"), edge("al", "s1", "STAGE_OF"), edge("al", "u", "CONTAINS")]
        )
        graph, audit = self.build()
        self.assertIn("t", audit["excluded"])
        self.assertNotIn("u", audit["excluded"])
        self.assertNotIn("itunes_artist_id", graph["nodes"][0])
        self.graph["nodes"][0]["identity_status"] = "identity_locked"
        with self.assertRaises(ValueError):
            self.build()

    def test_versions_and_durations(self):
        for i, title, duration in [
            ("1", "Song", 91001),
            ("2", "Song", 91001),
            ("3", "Song", 93000),
            ("4", "Song (Live)", 91001),
            ("5", "Song", None),
        ]:
            self.graph["nodes"].append(node(i, title, "Song", itunes_track_id=i, duration_ms=duration))
            self.graph["edges"].append(edge("a", i))
        _, audit = self.build()
        self.assertEqual(audit["merged"], {"2": "1"})
