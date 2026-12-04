import unittest
from unittest.mock import Mock

from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.role_recovery import RoleRecovery


class RoleRecoveryTests(unittest.TestCase):
    def fixture(self):
        artist = {"id": "itunes:artist:10", "type": "Artist", "name": "Producer First",
                  "primary_role": "producer", "validation_status": "catalog_candidate"}
        song = {"id": "itunes:song:20", "type": "Song", "name": "Recording",
                "validation_status": "catalog_candidate"}
        album = {"id": "itunes:album:30", "type": "Album", "name": "Album",
                 "validation_status": "catalog_candidate"}
        edge = {"source": album["id"], "target": song["id"], "relation": "CONTAINS",
                "source_url": "https://example.org/tracklist", "source_record": "album:30:track:20",
                "evidence": "Tracklist includes recording", "validation_status": "catalog_candidate"}
        preview = {"run_id": "v6.1-preview-001", "scope": "v61_role_competition",
                   "nodes": [artist, song, album], "edges": [edge],
                   "catalog_associations": [{"artist_id": artist["id"], "track_id": song["id"]}]}
        association = {"artist_id": artist["id"], "track_id": song["id"],
                       "source_system": "itunes", "source_url": "https://itunes.apple.com/lookup?id=10",
                       "source_record": "artistId=10;trackId=20", "evidence": "Catalog track artistId=10",
                       "relation_status": "catalog_association_role_unresolved",
                       "storage_rights": "pending"}
        return preview, association

    def credit(self, role, evidence):
        return {"artist_id": "itunes:artist:10", "track_id": "itunes:song:20",
                "recording_id": "itunes:song:20", "role": role,
                "source_system": "official_label", "source_url": "https://example.org/credits/20",
                "source_record": "credits:20:" + role, "evidence": evidence,
                "confidence": "0.95", "validation_status": "human_verified",
                "storage_rights": "permitted", "reviewed_by": "fixture_reviewer"}

    def test_catalog_artist_and_role_prior_create_no_credit(self):
        preview, association = self.fixture()
        graph = RoleRecovery(preview, [association])
        self.assertEqual(graph.metrics()["new_role_edges"],
                         {"PERFORMED": 0, "PRODUCED": 0, "SONGWRITER_OF": 0})
        self.assertEqual(graph.metrics()["unresolved_associations"], 1)
        self.assertEqual(graph.preview()["nodes"], preview["nodes"])
        self.assertEqual(graph.preview()["edges"], preview["edges"])
        self.assertNotIn("catalog_associations", graph.preview())

    def test_two_explicit_roles_can_coexist_on_same_recording(self):
        preview, association = self.fixture()
        graph = RoleRecovery(preview, [association])
        graph.add_credit_evidence([self.credit("producer", "Producer credit: Producer First"),
                                   self.credit("performer", "Vocal performer credit: Producer First")])
        self.assertEqual(graph.metrics()["new_role_edges"],
                         {"PERFORMED": 1, "PRODUCED": 1, "SONGWRITER_OF": 0})
        self.assertEqual(graph.metrics()["multi_role_pairs"], 1)
        self.assertEqual(graph.metrics()["nodes"], 3)
        self.assertEqual(graph.metrics()["baseline_semantic_edges_preserved"], 1)

    def test_unreviewed_wrong_recording_and_pending_rights_are_rejected(self):
        preview, association = self.fixture()
        graph = RoleRecovery(preview, [association])
        unreviewed = self.credit("producer", "Producer credit")
        unreviewed["validation_status"] = "candidate"
        wrong = self.credit("producer", "Producer credit")
        wrong["recording_id"] = "itunes:song:other-version"
        pending = self.credit("producer", "Producer credit")
        pending["storage_rights"] = "pending"
        graph.add_credit_evidence([unreviewed, wrong, pending])
        self.assertEqual(len(graph.accepted_credits), 0)
        self.assertEqual({r["review_reason"] for r in graph.evidence_review},
                         {"manual_credit_review_required", "recording_id_not_exact_track_id",
                          "storage_rights_not_confirmed"})

    def test_role_import_does_not_send_catalog_links(self):
        preview, association = self.fixture()
        graph = RoleRecovery(preview, [association])
        driver, session, tx = Mock(), Mock(), Mock()
        driver.session.return_value.__enter__ = Mock(return_value=session)
        driver.session.return_value.__exit__ = Mock(return_value=False)

        def tx_run(query, **params):
            answer = Mock()
            if "AS hashes" in query:
                answer.single.return_value = {"nodes": 0, "hashes": []}
            elif "AS imported" in query:
                answer.single.return_value = {"imported": len(params["rows"])}
            return answer

        tx.run.side_effect = tx_run
        session.execute_write.side_effect = lambda callback: callback(tx)
        session.run.return_value.single.return_value = {"nodes": 3, "edges": 1}
        receipt = import_private_preview(driver, graph.preview())
        self.assertEqual(receipt["edges"], 1)
        self.assertFalse(any("VMGCatalogLink" in call.args[0] for call in tx.run.call_args_list))

    def test_layered_run_preserves_catalog_connectivity_without_role_claim(self):
        preview, association = self.fixture()
        graph = RoleRecovery(preview, [association])
        layered = graph.preview(preserve_catalog_layer=True)
        metrics = graph.metrics(preserve_catalog_layer=True)
        self.assertEqual(layered["scope"], "v61_layered_role_recovery")
        self.assertEqual(layered["catalog_associations"][0]["artist_id"], association["artist_id"])
        self.assertEqual(len(layered["edges"]), 1)
        self.assertEqual(metrics["catalog_links_in_discovery_layer"], 1)
        self.assertEqual(metrics["combined_layer_orphan_nodes"], 0)
        self.assertEqual(metrics["semantic_orphan_nodes"], 1)
        self.assertFalse(metrics["catalog_is_semantic_edge"])
        self.assertEqual(metrics["new_role_edges"]["PERFORMED"], 0)

    def test_layered_import_counts_catalog_separately(self):
        preview, association = self.fixture()
        graph = RoleRecovery(preview, [association])
        driver, session, tx = Mock(), Mock(), Mock()
        driver.session.return_value.__enter__ = Mock(return_value=session)
        driver.session.return_value.__exit__ = Mock(return_value=False)

        def tx_run(query, **params):
            answer = Mock()
            if "AS hashes" in query:
                answer.single.return_value = {"nodes": 0, "hashes": []}
            elif "AS imported" in query:
                answer.single.return_value = {"imported": len(params["rows"])}
            return answer

        tx.run.side_effect = tx_run
        session.execute_write.side_effect = lambda callback: callback(tx)
        session.run.return_value.single.return_value = {
            "nodes": 3, "edges": 1, "catalog_associations": 1}
        receipt = import_private_preview(driver, graph.preview(preserve_catalog_layer=True))
        self.assertEqual(receipt["edges"], 1)
        self.assertEqual(receipt["catalog_associations"], 1)
        self.assertTrue(any("VMGCatalogLink" in call.args[0] for call in tx.run.call_args_list))
