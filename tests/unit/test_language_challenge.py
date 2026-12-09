import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.evaluation.language_challenge import challenge_records, run_language_challenge
from vietmusicgraph.graphrag.repository import LocalGraphRepository
from vietmusicgraph.graphrag.service import GraphQA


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

    def test_model_plans_and_fallbacks_are_reported_separately(self):
        service = GraphQA(LocalGraphRepository(sample_preview()))
        reference = {
            **self.reference,
            "intent": "credits",
            "question_type": "single_hop",
            "target_entities": [item["id"] for item in service.repository.lookup("Bài thử")],
            "reference_entities": [item["id"] for item in service.repository.lookup("Nghệ sĩ A")],
            "reference_number": None,
            "reference_edge_ids": list(service.repository.edges),
            "reference_source_urls": [],
        }
        model = Mock(metadata={"model": "fixture"}, options={})
        proposal = {"intent": "credits", "entities": ["Bài thử"], "required_relations": [], "max_hops": 1}
        model.generate.side_effect = [
            {"text": json.dumps(proposal), "latency_seconds": 0.01},
            {"text": "{}", "latency_seconds": 0.01},
        ]
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            challenge, benchmark = folder / "challenge.jsonl", folder / "reference.jsonl"
            jsonl(benchmark, [reference])
            jsonl(
                challenge,
                [
                    {
                        "id": "a",
                        "category": "paraphrase",
                        "reference_id": "frozen",
                        "question": "Bài thử do ai hát?",
                    },
                    {"id": "b", "category": "unsupported", "question": "Trời mưa lúc thu âm bao nhiêu phút?"},
                ],
            )
            run_language_challenge(service, challenge, benchmark, benchmark, benchmark, folder, model=model)
            with (folder / "language_planning_metrics.csv").open(encoding="utf-8", newline="") as stream:
                by_mode = {row["mode"]: row for row in csv.DictReader(stream)}
        self.assertEqual(by_mode["slm_plan"]["intent_correct"], "1.0")
        self.assertEqual(by_mode["deterministic_fallback"]["abstention_correct"], "1.0")
