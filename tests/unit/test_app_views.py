"""Exercise application identity, evidence and path policies on a known graph."""

import tempfile
import unittest
from pathlib import Path

from app.backend.views import SnapshotView
from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.knowledge_graph.snapshot import export_run


class AppSnapshotTests(unittest.TestCase):
    def test_artist_lookup_and_traversal_preserve_candidate_status(self):
        preview = sample_preview()
        preview["nodes"].append(
            {**preview["nodes"][0], "id": "artist:2", "name": "Nghệ sĩ B", "aliases": "Bí danh B"}
        )
        preview["edges"].append(
            {
                **preview["edges"][0],
                "source": "artist:2",
                "validation_status": "inferred_candidate",
                "evidence": "Inferred test evidence",
            }
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            export_run(root, preview, configuration={}, sources=[], code_commit=None, rights="permitted")
            view = SnapshotView.read("G0", root)
            self.assertEqual(view.search("Bi danh B", "Artist", 3)[0]["id"], "artist:2")
            self.assertFalse(view.path("artist:1", "artist:2", "strict", 2)["found"])
            route = view.path("artist:1", "artist:2", "working", 2)
            self.assertTrue(route["found"])
            self.assertEqual([node["id"] for node in route["nodes"]], ["artist:1", "song:1", "artist:2"])
            self.assertEqual(route["edges"][1]["evidence"][0]["status"], "inferred_candidate")
            self.assertFalse(view.path("artist:1", "artist:2", "working", 1)["found"])
            self.assertEqual(view.statistics("strict")["policy_relationships"], 1)

    def test_shared_producer_examples_require_two_distinct_credited_songs(self):
        preview = sample_preview()
        artist, song = preview["nodes"]
        preview["nodes"].extend(
            [
                {**artist, "id": "artist:2", "name": "Nghệ sĩ B"},
                {**artist, "id": "artist:producer", "name": "Nhà sản xuất C"},
                {**song, "id": "song:2", "name": "Bài thứ hai"},
            ]
        )
        credit = preview["edges"][0]
        preview["edges"].extend(
            [
                {**credit, "source": "artist:2", "target": "song:2"},
                {**credit, "source": "artist:producer", "relation": "PRODUCED"},
                {
                    **credit,
                    "source": "artist:producer",
                    "target": "song:2",
                    "relation": "PRODUCED",
                    "validation_status": "inferred_candidate",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            export_run(root, preview, configuration={}, sources=[], code_commit=None, rights="permitted")
            view = SnapshotView.read("G0", root)
            self.assertIsNone(view.shared_producer_pair("strict"))
            self.assertEqual(view.shared_producer_pair("working"), ("Nghệ sĩ A", "Nghệ sĩ B"))
