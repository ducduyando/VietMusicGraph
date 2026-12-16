import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.knowledge_graph.evidence import evidence_record
from vietmusicgraph.knowledge_graph.storage_projection import (
    complete_storage_rows,
    local_storage_authorization,
    rights_projection,
)


class StorageProjectionTests(unittest.TestCase):
    def test_full_projection_preserves_rights_metadata_and_isolated_nodes(self):
        graph = sample_preview()
        graph["nodes"].append(
            {"id": "artist:isolated", "type": "Artist", "name": "Isolated artist", "source_urls": [],
             "storage_rights": "pending"}
        )
        edge = graph["edges"][0]
        evidence = evidence_record({**edge, "storage_rights": "pending", "source_revision": "100"})
        edge["evidence_records"] = [evidence]
        edge["source_license"] = "fixture license"
        nodes, edges = complete_storage_rows(graph)
        self.assertEqual(len(nodes), 3)
        isolated = next(node for node in nodes if node["id"] == "artist:isolated")
        self.assertEqual(isolated["name"], "Isolated artist")
        self.assertEqual(json.loads(isolated["source_metadata"]), {"storage_rights": "pending"})
        provenance = json.loads(edges[0]["provenance"])
        self.assertEqual(provenance["relationship"]["source_license"], "fixture license")
        [record] = provenance["records"]
        self.assertEqual(record, {key: value for key, value in evidence.items() if key != "evidence"})
        self.assertEqual(edge["evidence_records"], [evidence])

    def test_authorization_is_bound_to_candidate_and_scope(self):
        decision = {
            "candidate_sha256": "test-candidate",
            "scope": "neo4j_local_graph_metadata",
            "basis_reference": "synthetic fixture only",
            "authorized_by": "test operator",
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "authorization.json"
            path.write_text(json.dumps(decision), encoding="utf-8")
            self.assertEqual(len(local_storage_authorization(path, "test-candidate")), 64)
            with self.assertRaises(ValueError):
                local_storage_authorization(path, "different-candidate")
            path.write_text(json.dumps({**decision, "scope": "public_distribution"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                local_storage_authorization(path, "test-candidate")

    def test_licensed_fact_retains_scope_without_vendor_fields(self):
        graph = sample_preview()
        edge = graph["edges"][0]
        graph["nodes"][0]["itunes_artist_id"] = "123"
        graph["nodes"][0]["source_urls"] = ["https://music.apple.com/vn/artist/x/123"]
        pending = evidence_record(
            {
                **edge,
                "source_url": "https://music.apple.com/vn/album/x/111?i=4",
                "storage_rights": "pending",
            }
        )
        permitted = evidence_record(
            {
                **edge,
                "source_url": "https://vi.wikipedia.org/w/index.php?oldid=100",
                "storage_rights": "CC-BY-SA_attribution_required",
                "validation_status": "source_supported_candidate",
            }
        )
        edge["evidence_records"] = [pending, permitted]
        edge["relationship_scope"] = "verified-stage"
        policy = UsagePolicy(
            {"wikipedia": {"kg_storage": "permitted", "basis": "test", "license": "CC-BY-SA"}}
        )
        result, failures = rights_projection(graph, policy)
        self.assertFalse(failures)
        self.assertEqual(len(result["edges"]), 1)
        stored = result["edges"][0]
        self.assertEqual(stored["relationship_scope"], "verified-stage")
        self.assertEqual([e["id"] for e in stored["evidence_records"]], [permitted["id"]])
        self.assertTrue(all(n["id"].startswith("licensed:") for n in result["nodes"]))
        self.assertNotIn("itunes", str(result))
        self.assertEqual(edge["evidence_records"][0]["storage_rights"], "pending")

    def test_pending_wikipedia_assertion_does_not_clear(self):
        graph = sample_preview()
        graph["edges"][0].update(
            source_url="https://vi.wikipedia.org/w/index.php?oldid=100", storage_rights="pending"
        )
        policy = UsagePolicy(
            {"wikipedia": {"kg_storage": "permitted", "basis": "test", "license": "CC-BY-SA"}}
        )
        result, failures = rights_projection(graph, policy)
        self.assertFalse(result["edges"])
        self.assertEqual(failures["licensed_source_record_still_pending"], 1)
