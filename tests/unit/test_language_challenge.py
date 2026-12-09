import unittest

from vietmusicgraph.evaluation.language_challenge import challenge_records


class LanguageChallengeTests(unittest.TestCase):
    reference = {
        "question_id": "frozen",
        "question": 'Ai trình bày "Bài thử"?',
        "answerable": True,
        "split": "test",
        "required_hops": 1,
        "uses_analytics": False,
        "reference_entities": ["artist:one"],
    }

    def test_rephrasing_reuses_frozen_evidence_without_mutating_reference(self):
        edited = {
            "id": "case-1",
            "category": "paraphrase",
            "reference_id": "frozen",
            "question": 'Mình nghe "Bài thử" hôm qua. Cho hỏi giọng hát là của ai vậy?',
        }
        ((challenge, original),) = challenge_records([edited], [self.reference])
        self.assertEqual(challenge["question_id"], "case-1")
        self.assertEqual(challenge["question"], edited["question"])
        self.assertEqual(challenge["reference_entities"], original["reference_entities"])
        self.assertEqual(original["question_id"], "frozen")

    def test_abstention_does_not_inherit_an_answer(self):
        row = {"id": "case-2", "category": "unsupported", "question": "Đo nhịp tim của người hát."}
        ((challenge, _),) = challenge_records([row], [])
        self.assertFalse(challenge["answerable"])
        self.assertEqual(challenge["reference_entities"], [])

    def test_rejects_duplicates_and_wrong_reference_category(self):
        row = {"id": "case-3", "category": "ambiguous_name", "question": "Cho mình bản Intro đó."}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            list(challenge_records([row, row], []))
        row.update(category="multi_relation", reference_id="frozen")
        with self.assertRaisesRegex(ValueError, "multi-hop"):
            list(challenge_records([row], [self.reference]))
