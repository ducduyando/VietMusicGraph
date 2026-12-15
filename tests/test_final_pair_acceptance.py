from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    from final_pair_acceptance import pair_candidates, supported


class FinalPairTests(unittest.TestCase):
    def test_schema_pairs_distinguish_direction_and_no_relation(self):
        artist = {"type": "Artist"}
        organization = {"type": "Organization"}
        song = {"type": "Song"}
        self.assertEqual(
            list(pair_candidates([organization, artist, song])),
            [(organization, artist, ["NO_RELATION", "R_MANAGED_BY"])],
        )
        classes = next(pair_candidates([artist, artist]))[2]
        self.assertIn("F_COACHED_BY", classes)
        self.assertIn("R_COACHED_BY", classes)
        self.assertNotIn("R_PERFORMED_WITH", classes)

    def test_evidence_requires_exact_text_and_accepts_nearby_coreference(self):
        text = "Lan dự cuộc thi. Cô về đội của huấn luyện viên An."
        a = {"start": 0, "end": 3}
        b = {"start": text.index("An"), "end": text.index("An") + 2}
        self.assertTrue(supported(text, a, b, "COACHED_BY", text[text.index("Cô") :]))
        self.assertFalse(supported(text, a, b, "MANAGED_BY", text))
        self.assertFalse(supported(text, a, b, "COACHED_BY", "Lan do An huấn luyện"))
