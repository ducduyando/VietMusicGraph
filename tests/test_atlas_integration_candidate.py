import unittest

from vietmusicgraph.knowledge_graph.atlas_wikipedia import graph_id
from vietmusicgraph.workflows.atlas_integration import merge
from tests.unit.test_graph_schema import sample_preview


class AtlasIntegrationTests(unittest.TestCase):
    def test_catalog_credit_does_not_replace_existing_evidence(self):
        base = sample_preview()
        row = base["edges"][0]
        atlas = {
            "nodes": [{**node, "id": graph_id(node["id"])} for node in base["nodes"]],
            "edges": [
                {
                    **row,
                    "source": graph_id(row["source"]),
                    "target": graph_id(row["target"]),
                    "attribution_method": "itunes_explicit_credit",
                }
            ],
        }
        graph, discovery, _, _ = merge(base, atlas, "trial", {})
        self.assertEqual(len(graph["edges"]), 1)
        self.assertEqual(graph["edges"][0]["attribution_method"], row["attribution_method"])
        self.assertEqual(discovery[0]["reason"], "recording_credit_not_corroborated")

    def test_conflicting_identity_signals_fail(self):
        base = sample_preview()
        source = base["nodes"][0]
        source["wikidata_qid"] = "Q1"
        base["nodes"].append({**source, "id": "another", "wikidata_qid": "Q2"})
        atlas = {"nodes": [{**source, "wikidata_qid": "Q2"}], "edges": []}
        with self.assertRaisesRegex(ValueError, "Conflicting identity"):
            merge(base, atlas, "trial", {})

    def test_literal_feature_credit_keeps_working_status_and_storage_rights(self):
        base = sample_preview()
        artist, song = base["nodes"]
        artist.update(name="Singer", aliases=["Guest Name"], itunes_artist_id="33")
        song.update(name="Track (feat. Guest Name)", itunes_track_id="22")
        credit = {
            **base["edges"][0],
            "relation": "FEATURED_ON",
            "source_url": "https://music.apple.com/vn/album/a/11?i=22",
            "source_record": "trackId=22;artistId=33",
            "evidence": "Host — Track (feat. Guest Name)",
            "attribution_method": "itunes_explicit_credit",
            "validation_status": "inferred_candidate",
            "storage_rights": "pending",
        }
        atlas = {**base, "edges": [credit]}
        graph, discovery, _, _ = merge(base, atlas, "trial", {})
        self.assertFalse(discovery)
        restored = next(row for row in graph["edges"] if row["relation"] == "FEATURED_ON")
        self.assertEqual(restored["validation_status"], "inferred_candidate")
        self.assertEqual(restored["storage_rights"], "pending")
        for details in (
            {"source_record": "trackId=22;artistId=34"},
            {"source_url": "https://music.apple.com/vn/album/a/11?i=21"},
            {"evidence": "Guest Name — Track (feat. Someone Else)"},
        ):
            with self.subTest(details=details):
                invalid = {**atlas, "edges": [{**credit, **details}]}
                _, dropped, _, _ = merge(base, invalid, "trial", {})
                self.assertEqual(dropped[0]["reason"], "recording_credit_not_corroborated")

    def test_joint_performer_credit_accepts_wikipedia_disambiguator(self):
        entities = sample_preview()
        artist, song = entities["nodes"]
        artist.update(name="Guest Name (ca s\u0129)", itunes_artist_id="33")
        song.update(name="Track", itunes_track_id="22")
        credit = {
            **entities["edges"][0],
            "relation": "PERFORMED",
            "source_url": "https://music.apple.com/vn/album/a/11?i=22",
            "source_record": "trackId=22;artistId=33",
            "evidence": "Host & Guest Name \u2014 Track",
            "attribution_method": "itunes_explicit_credit",
            "validation_status": "inferred_candidate",
            "storage_rights": "pending",
        }
        frozen = {**entities, "edges": []}
        graph, discovery, _, _ = merge(frozen, {**entities, "edges": [credit]}, "trial", {})
        self.assertFalse(discovery)
        self.assertEqual(graph["edges"][0]["relation"], "PERFORMED")
        generic = {**credit, "attribution_method": "artist_default_role"}
        graph, discovery, _, _ = merge(frozen, {**entities, "edges": [generic]}, "trial", {})
        self.assertFalse(graph["edges"])
        self.assertEqual(discovery[0]["reason"], "catalog_credit_without_verified_role")
