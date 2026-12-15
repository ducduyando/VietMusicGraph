from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from vietmusicgraph.enrichment.music_extraction import Dictionary

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    from compare_career_ai import Predictions
    from remediate_career_acceptance import restored_spans, structured_relations


class AcceptanceRemediationTests(unittest.TestCase):
    def test_surface_recovery_preserves_boundaries_and_type(self):
        text = "A chơi với Sao–Mai, còn Sao–Maiden đứng ngoài."
        result = list(
            restored_spans(
                [{"text": "sao-mai", "type": "Artist"}, {"text": "A", "type": "bogus"}], text, ["Artist"]
            )
        )
        self.assertEqual([text[start:end] for start, end, _ in result], ["Sao–Mai"])

    def test_directed_relation_rejects_wrong_schema_and_wrong_quote(self):
        from collections import Counter

        text = "An do Bình huấn luyện."
        prediction = Predictions(text, Dictionary({"nodes": [], "edges": []}))
        a = prediction.mention(0, 2, "Artist")
        b = prediction.mention(6, 10, "Artist")
        schema = {
            "relations": {
                name: [["Artist"], "Organization" if name in {"MANAGED_BY", "SIGNED_TO_LABEL"} else "Artist"]
                for name in (
                    "WROTE_EXCLUSIVELY_FOR",
                    "PERFORMED_WITH",
                    "MEMBER_OF",
                    "CO_FOUNDED_GROUP_WITH",
                    "MANAGED_BY",
                    "SIGNED_TO_LABEL",
                    "COACHED_BY",
                )
            }
        }
        counters = Counter()
        left, right = a, b
        answer = {
            "items": [
                {"type": "MANAGED_BY", "source": left, "target": right, "evidence": text},
                {"type": "COACHED_BY", "source": left, "target": right, "evidence": "Bình huấn luyện"},
                {"type": "COACHED_BY", "source": left, "target": right, "evidence": text},
            ]
        }
        structured_relations(prediction, list(prediction.entities.values()), answer, schema, counters)
        self.assertEqual(prediction.relations, {("COACHED_BY", a, b, "", "")})
        self.assertEqual(counters["schema_or_direction"], 1)
        self.assertEqual(counters["quote_does_not_bind_both_spans"], 1)
