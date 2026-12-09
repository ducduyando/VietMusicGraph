import json
import unittest
from unittest.mock import Mock

from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.evaluation.fair_graphrag import common_test_questions
from vietmusicgraph.graphrag.model_reasoning import (
    answer_with_model,
    grounded_generation,
    model_plan,
    production_answer,
    verbalize_verified_answer,
)
from vietmusicgraph.graphrag.repository import LocalGraphRepository
from vietmusicgraph.graphrag.service import GraphQA


def _reply(value):
    return {
        "text": json.dumps(value, ensure_ascii=False),
        "latency_seconds": 0.01,
        "model": {"revision": "fixture"},
    }


class ModelReasoningTests(unittest.TestCase):
    def setUp(self):
        self.service = GraphQA(LocalGraphRepository(sample_preview()))
        self.question = 'Ai trình bày "Bài thử"?'
        self.plan = {
            "intent": "credits",
            "entities": ["Bài thử"],
            "required_relations": ["PERFORMED"],
            "max_hops": 1,
        }
        self.answer = {
            "answer": "Nghệ sĩ A",
            "entities": ["Nghệ sĩ A"],
            "fact_ids": ["1"],
            "evidence_ids": ["1.1"],
            "numeric": [],
            "abstain": False,
            "uncertain": False,
        }

    def test_model_plan_and_citation_use_snapshot_evidence(self):
        model = Mock()
        model.generate.side_effect = [_reply(self.plan), _reply(self.answer)]
        response = answer_with_model(self.service, model, self.question)
        self.assertEqual(response["planning"]["mode"], "slm_plan")
        self.assertEqual(response["execution_mode"], "slm_graph_grounded")
        self.assertEqual(response["cited_fact_ids"], response["paths"][0]["relationship_ids"])
        self.assertEqual(response["cited_evidence_ids"], response["facts"][0]["evidence_refs"])

    def test_invalid_plan_and_unretrieved_citation_fall_back(self):
        model = Mock()
        model.generate.side_effect = [
            _reply({**self.plan, "required_relations": ["DELETE"]}),
            _reply({**self.answer, "evidence_ids": ["X"]}),
        ]
        response = answer_with_model(self.service, model, self.question)
        self.assertEqual(response["planning"]["mode"], "deterministic_fallback")
        self.assertEqual(response["execution_mode"], "deterministic_fallback")
        self.assertFalse(response["abstained"])

    def test_wrong_count_cannot_replace_measured_number(self):
        q = '"Nghệ sĩ A" có bao nhiêu bài hát?'
        base = self.service.answer(q)
        self.assertEqual(base["numeric_answer"], 1)
        model = Mock()
        model.generate.return_value = _reply({**self.answer, "answer": "7", "numeric": [7], "entities": []})
        result = grounded_generation(self.service, model, q, base, fallback=False)
        self.assertEqual(result["execution_mode"], "insufficient_evidence")
        self.assertIsNone(result["numeric_answer"])

    def test_plan_must_name_an_entity_present_in_the_question(self):
        model = Mock()
        model.generate.return_value = _reply(self.plan)
        plan, state = model_plan(self.service, model, 'Ai trình bày "Tên chưa có"?')
        self.assertEqual(state["mode"], "deterministic_fallback")
        self.assertFalse(plan.selected_entities)

    def test_production_verbalization_preserves_numbers_paths_and_citations(self):
        question = '"Nghệ sĩ A" có bao nhiêu bài hát?'
        base = self.service.answer(question, method="deterministic")
        model = Mock()
        model.generate.return_value = _reply({"presentation": "snapshot"})
        result = production_answer(self.service, model, question)
        self.assertEqual(result["execution_mode"], "slm_verified_verbalization")
        self.assertEqual(result["planning"]["mode"], "deterministic")
        self.assertEqual(result["numeric_answer"], 1)
        for field in ("facts", "sources", "paths", "answer_entities"):
            self.assertEqual(result[field], base[field])
        self.assertTrue(result["answer"].endswith(base["answer"]))
        model.generate.return_value = _reply({"presentation": "invent a number"})
        self.assertEqual(verbalize_verified_answer(model, question, base)["answer"], base["answer"])

    def test_benchmark_subset_shared_and_order_independent(self):
        source = [
            {
                "question_id": str(i),
                "split": "test" if i < 11 else "development",
                "question_type": "hop",
                "required_hops": i % 3,
                "answerable": i % 4 > 0,
            }
            for i in range(14)
        ]
        first = common_test_questions(source, 42, 6)
        self.assertEqual(first, common_test_questions(list(reversed(source)), 42, 6))
        self.assertEqual(len({row["question_id"] for row in first}), 6)
        self.assertTrue(all(row["split"] == "test" for row in first))
