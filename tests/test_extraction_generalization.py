import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    from extraction_bio_validation import decode
    from extraction_generalization import TOKEN, span_features
except ModuleNotFoundError as error:
    if error.name not in {"joblib", "sklearn"}:
        raise
    decode = None


@unittest.skipIf(decode is None, "Research ML dependencies are optional")
class ExtractionGeneralizationTests(unittest.TestCase):
    def test_bio_keeps_exact_offsets_and_separates_entity_types(self):
        text = "M\u1ef9 T\u00e2m, H\u1ecda mi"
        tokens = list(TOKEN.finditer(text))
        result = decode(tokens, ["B-Artist", "I-Artist", "O", "I-Song", "I-Song"])
        self.assertEqual(
            [(text[start:end], kind) for start, end, kind in result],
            [(text[:6], "Artist"), (text[8:], "Song")],
        )

    def test_quote_cues_support_unicode(self):
        text = "\u201cMua\u201d"
        features = span_features(text, (1, 4, "Song"), {"rules"})
        self.assertTrue(features["left_quote"])
        self.assertTrue(features["right_quote"])

    def test_independent_annotation_shorthand_preserves_management_direction(self):
        from evaluate_independent_extraction import annotation_block

        annotation = annotation_block(
            ["A:Artist One;Artist Two", "O:Company", "M*:Artist One;Artist Two;Company"]
        )
        self.assertEqual(
            annotation["R"],
            [["MANAGED_BY", "Artist One", "Company"], ["MANAGED_BY", "Artist Two", "Company"]],
        )
