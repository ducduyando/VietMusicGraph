"""Integration check for the exported private v6.1 snapshot, when present."""
import json
from pathlib import Path
import unittest

from vietmusicgraph.models import NODE_TYPES, SCHEMA


ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "data/runs/v6.1-preview-001"


@unittest.skipUnless((RUN / "preview.json").exists(), "v6.1 snapshot has not been built")
class V61SnapshotTests(unittest.TestCase):
    def test_layers_counts_budget_and_provenance(self):
        preview = json.loads((RUN / "preview.json").read_text(encoding="utf-8"))
        metrics = json.loads((RUN / "metrics.json").read_text(encoding="utf-8"))
        nodes, edges, catalog = preview["nodes"], preview["edges"], preview["catalog_associations"]
        by_id = {n["id"]: n for n in nodes}
        self.assertEqual(len(by_id), len(nodes))
        self.assertLessEqual(len(nodes), 2200)
        self.assertEqual(len(nodes), metrics["nodes"])
        self.assertEqual(len(edges), metrics["semantic_edges"])
        self.assertEqual(len(catalog), metrics["catalog_associations_materialized"])
        self.assertTrue(all(n["type"] in NODE_TYPES for n in nodes))
        self.assertEqual(len(edges), len({(e["source"], e["relation"], e["target"]) for e in edges}))
        for edge in edges:
            self.assertEqual((by_id[edge["source"]]["type"], by_id[edge["target"]]["type"]),
                             SCHEMA[edge["relation"]])
            self.assertTrue(all(edge.get(k) for k in ("source_url", "source_record", "evidence")))
            if edge["relation"] in {"PERFORMED", "PRODUCED", "SONGWRITER_OF"}:
                self.assertEqual(edge["validation_status"], "role_verified")
        for link in catalog:
            self.assertEqual(by_id[link["artist_id"]]["type"], "Artist")
            self.assertEqual(by_id[link["track_id"]]["type"], "Song")
            self.assertEqual(link["relation_status"], "catalog_association_role_unresolved")
            self.assertTrue(all(link.get(k) for k in ("source_url", "evidence", "storage_rights")))
