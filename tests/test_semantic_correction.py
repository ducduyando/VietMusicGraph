import unittest

from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.workflows.semantic_correction import correct_edges


class SemanticCorrectionTests(unittest.TestCase):
    def test_catalog_only_roles_do_not_enter_semantic_frame(self):
        parent = {
            "run_id": "g2",
            "source": "artist:1",
            "target": "song:1",
            "relation": "PRODUCED",
            "source_url": "https://music.example/track/1",
            "source_record": "trackId=1;artistId=1",
            "evidence": "catalog artist ID",
            "attribution_method": "artist_default_role",
            "validation_status": "inferred_candidate",
            "storage_rights": "pending",
        }
        graph = {"edges": [parent]}
        semantic, discovery, decisions = correct_edges(graph, {})
        self.assertEqual(semantic, [])
        self.assertEqual(discovery[0]["parent_relationship"], parent)
        self.assertEqual(decisions[0]["g3_relation"], "CATALOG_ASSOCIATION")

        credit = {
            "relation": "PRODUCED",
            "source_url": "https://label.example/release/1",
            "source_record": "song:1:credits",
            "evidence": "Explicit producer credit.",
            "attribution_method": "recording_credit_corroboration",
        }
        semantic, discovery, decisions = correct_edges(graph, {relationship_id(parent): credit})
        self.assertEqual(discovery, [])
        self.assertEqual(semantic[0]["validation_status"], "source_supported_candidate")
        self.assertEqual({r["storage_rights"] for r in edge_evidence(semantic[0])}, {"pending"})
        self.assertEqual(len(edge_evidence(semantic[0])), 2)
        self.assertEqual(parent["validation_status"], "inferred_candidate")
        self.assertEqual(decisions[0]["reason"], "recording_specific_credit")
        with self.assertRaises(ValueError):
            correct_edges(graph, {"unrecognized-parent-edge": credit})
