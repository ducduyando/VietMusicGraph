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
        self.assertEqual(discovery[0]["reason"], "catalog_credit_without_verified_role")

    def test_conflicting_identity_signals_fail(self):
        base = sample_preview()
        source = base["nodes"][0]
        source["wikidata_qid"] = "Q1"
        base["nodes"].append({**source, "id": "another", "wikidata_qid": "Q2"})
        atlas = {"nodes": [{**source, "wikidata_qid": "Q2"}], "edges": []}
        with self.assertRaisesRegex(ValueError, "Conflicting identity"):
            merge(base, atlas, "trial", {})
