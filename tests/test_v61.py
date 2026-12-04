import unittest
from unittest.mock import Mock

from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.v61_pipeline import V61Preview


class V61Tests(unittest.TestCase):
    def fixture(self):
        artist = {"id": "itunes:artist:1", "type": "Artist", "name": "Fixture",
                  "source_url": "https://itunes.apple.com/artist/1", "source_system": "itunes",
                  "validation_status": "catalog_candidate"}
        song = {"id": "itunes:song:2", "type": "Song", "name": "Recording",
                "source_url": "https://itunes.apple.com/song/2", "source_system": "itunes",
                "validation_status": "catalog_candidate"}
        edge = {"source": artist["id"], "target": song["id"], "relation": "PERFORMED",
                "source_url": "https://itunes.apple.com/song/2", "source_system": "itunes",
                "source_record": "trackId=2;artistId=1", "evidence": "Explicit catalog track artistId=1",
                "validation_status": "catalog_candidate"}
        catalog = {"artist_id": artist["id"], "song_id": song["id"],
                   "source_url": edge["source_url"], "source_system": "itunes",
                   "source_record": edge["source_record"], "evidence": edge["evidence"]}
        v5 = {"run_id": "v5-preview-001", "nodes": [artist, song], "edges": [edge]}
        v6 = {"run_id": "v6-preview-001", "nodes": [artist], "edges": []}
        return v5, v6, catalog

    def test_catalog_recovers_song_without_performed(self):
        v5, v6, catalog = self.fixture()
        graph = V61Preview(v5, v6, {"competitions": []}, [catalog], {}, max_nodes=2)
        graph.restore_catalog_songs()
        metrics = graph.metrics()
        self.assertEqual(metrics["restored_songs"], 1)
        self.assertEqual(metrics["catalog_associations_materialized"], 1)
        self.assertEqual(metrics["songs_connected_catalog"], 1)
        self.assertEqual(metrics["songs_connected_semantic"], 0)
        self.assertEqual(metrics["semantic_edges"], 0)
        self.assertEqual(graph.preview()["catalog_associations"][0]["relation_status"],
                         "catalog_association_role_unresolved")

    def test_catalog_does_not_bypass_node_budget(self):
        v5, v6, catalog = self.fixture()
        graph = V61Preview(v5, v6, {"competitions": []}, [catalog], {}, max_nodes=2)
        graph.graph.add_node({"id": "wikidata:competition:Q1", "type": "Competition", "name": "Fixture season"})
        graph.restore_catalog_songs()
        self.assertEqual(graph.metrics()["restored_songs"], 0)
        self.assertEqual(graph.metrics()["catalog_associations_materialized"], 0)

    def test_catalog_to_featured_artist_is_discovery_candidate_only(self):
        v5, v6, catalog = self.fixture()
        other = {"id": "itunes:artist:3", "type": "Artist", "name": "Guest",
                 "source_url": "https://itunes.apple.com/artist/3", "source_system": "itunes",
                 "validation_status": "catalog_candidate"}
        feature = {"source": other["id"], "target": "itunes:song:2", "relation": "FEATURED_ON",
                   "source_url": "https://itunes.apple.com/song/2", "source_system": "itunes",
                   "source_record": "title:feat", "evidence": "Guest named after feat. in title",
                   "validation_status": "title_feat_candidate_needs_review"}
        v5["nodes"].append(other)
        v5["edges"].append(feature)
        v6["nodes"].append(other)
        v6["nodes"].append(v5["nodes"][1])
        v6["edges"].append(feature)
        graph = V61Preview(v5, v6, {"competitions": []}, [catalog], {}, max_nodes=3)
        paths = graph.discovery_paths()
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0]["discovery_source"], "catalog_to_feature_candidate")
        self.assertEqual(paths[0]["validation_status"], "candidate")
        self.assertEqual(graph.metrics()["verified_edges"], 0)

    def test_import_uses_separate_catalog_relationship_and_checks_counts(self):
        v5, v6, catalog = self.fixture()
        graph = V61Preview(v5, v6, {"competitions": []}, [catalog], {}, max_nodes=2)
        graph.restore_catalog_songs()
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
        session.run.return_value.single.return_value = {"nodes": 2, "edges": 0,
                                                         "catalog_associations": 1}
        receipt = import_private_preview(driver, graph.preview())
        self.assertEqual(receipt["catalog_associations"], 1)
        self.assertEqual(receipt["edges"], 0)
        self.assertTrue(any("VMGCatalogLink" in call.args[0] for call in tx.run.call_args_list))
