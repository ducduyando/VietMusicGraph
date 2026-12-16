import sys
import unittest
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    from continue_career_extraction import contextual_ner, evidence_supported, pair_screen

from vietmusicgraph.enrichment.music_extraction import Dictionary


class ContinuedExtractionTests(unittest.TestCase):
    def test_admit_album_only_with_typed_context(self):
        library = Dictionary({"nodes": [{"id": "al:1", "name": "Lặng Im", "type": "Album"}], "edges": []})
        text = "Album Lặng Im đã ra mắt. Lặng Im là tên người dùng."
        prediction = contextual_ner(text, [], library)
        self.assertEqual(
            [(m["text"], m["type"]) for m in prediction.entities.values()], [("Lặng Im", "Album")]
        )
        self.assertEqual(list(prediction.links.values()), ["al:1"])

    def test_evidence_can_bind_an_endpoint_across_two_quotes(self):
        text = "Lan là thí sinh. Cô về đội của huấn luyện viên Huy."
        a, b = {"start": 0, "end": 3}, {"start": text.index("Huy"), "end": text.index("Huy") + 3}
        snippets = ["Lan là thí sinh.", "Cô về đội của huấn luyện viên Huy."]
        self.assertTrue(pair_screen(text, a, b, ["NO_RELATION", "F_COACHED_BY"]))
        self.assertTrue(evidence_supported(text, a, b, "COACHED_BY", snippets))
        self.assertFalse(evidence_supported(text, a, b, "COACHED_BY", snippets[1:]))
        self.assertFalse(evidence_supported(text, a, b, "MANAGED_BY", snippets))
