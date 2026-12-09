import unittest

from vietmusicgraph.graphrag.repository import LocalGraphRepository
from vietmusicgraph.graphrag.service import GraphQA


class NetworkAnswersTests(unittest.TestCase):
    def setUp(self):
        nodes = [
            {"id": "artist:a", "name": "Thái Hà", "type": "Artist"},
            {"id": "artist:b", "name": "Mai Chi", "type": "Artist"},
            {"id": "artist:c", "name": "Vân Anh", "type": "Artist"},
        ]
        repository = LocalGraphRepository({"run_id": "fixture", "nodes": nodes, "edges": []}, validate=False)
        analytics = {
            "artists": [
                {"id": "artist:a", "pagerank": 0.4, "core": 2},
                {"id": "artist:b", "pagerank": 0.2, "core": 1},
                {"id": "artist:c", "pagerank": 0.4, "core": 2},
            ],
        }
        self.qa = GraphQA(repository, analytics=analytics, analytics_path="artist_metrics.json")

    def test_core_reports_count_independently_of_result_limit(self):
        result = self.qa.answer("Ai ở trong lõi mạng?", method="hybrid_sna", limit=1)
        self.assertEqual(result["network_metrics"]["max_core"], 2)
        self.assertEqual(result["network_metrics"]["member_count"], 2)
        self.assertEqual(result["answer_entities"], ["artist:a"])
        self.assertEqual(result["sources"][0]["reference"], "fixture:working")

    def test_pagerank_comparison_and_tie(self):
        result = self.qa.answer('So sánh PageRank của "Mai Chi" và "Thái Hà"', method="hybrid_sna")
        self.assertEqual(result["answer_entities"], ["artist:a"])
        tied = self.qa.answer('So sánh PageRank của "Vân Anh" và "Thái Hà"', method="hybrid_sna")
        self.assertEqual(set(tied["answer_entities"]), {"artist:a", "artist:c"})
        self.assertFalse(tied["abstained"])

    def test_core_abstains_without_network_features(self):
        result = self.qa.answer("Mạng có hạt nhân nào?", method="multi_hop")
        self.assertTrue(result["abstained"])
        self.assertEqual(result["sources"], [])
