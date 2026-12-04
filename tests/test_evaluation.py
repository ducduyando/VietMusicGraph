import json
from pathlib import Path
import tempfile
import unittest
from vietmusicgraph.evaluation import create_review, evaluate_review
from vietmusicgraph.fixtures import load_fixture_graph
from vietmusicgraph.graph import read_csv, write_csv
from vietmusicgraph.metrics import stratified_sample
from vietmusicgraph.models import Edge, Graph
from vietmusicgraph.evaluation import REVIEW_FIELDS


class ReviewTests(unittest.TestCase):
    def example(self):
        # Ephemeral unit-test assertions, never output as actual source facts.
        graph = Graph()
        for i in range(40):
            graph.add_edge(Edge(f"test:artist:{i % 4}", f"test:recording:{i}", "PERFORMED" if i % 2 else "PRODUCED",
                                "https://vi.wikipedia.org/w/index.php?oldid=1", "wikipedia", f"test evidence {i}", f"test:{i}"))
        return graph

    def label(self, directory, *, correct=37, uncertain=3):
        rows = read_csv(Path(directory) / "manual_review.csv")
        for i, row in enumerate(rows):
            row.update(label="correct" if i < correct else "uncertain" if i < correct + uncertain else "incorrect",
                       reviewer="simulated-unit-test-reviewer", reviewed_at="2026-11-04T01:00:00+07:00")
        write_csv(Path(directory) / "manual_review.csv", rows, REVIEW_FIELDS)

    def test_review_starts_blank_and_cannot_pass(self):
        graph = self.example()
        with tempfile.TemporaryDirectory() as d:
            create_review(graph, d, "test")
            result = evaluate_review(graph, d)
            self.assertEqual(result["unreviewed"], 40)
            self.assertIsNone(result["precision"])
            self.assertFalse(result["passed"])

    def test_37_correct_required_uncertain_not_correct(self):
        graph = self.example()
        with tempfile.TemporaryDirectory() as d:
            create_review(graph, d, "test")
            self.label(d)
            result = evaluate_review(graph, d)
            self.assertTrue(result["passed"])
            self.assertEqual(result["precision"], 0.925)
            self.label(d, correct=36, uncertain=4)
            self.assertFalse(evaluate_review(graph, d)["passed"])

    def test_short_sample_not_padded_or_passed(self):
        graph, _ = load_fixture_graph(Path(__file__).parent / "fixtures")
        with tempfile.TemporaryDirectory() as d:
            manifest = create_review(graph, d, "fixture")
            self.assertEqual(manifest["sample_size"], len(graph.edges))
            self.label(d, correct=40, uncertain=0)
            self.assertFalse(evaluate_review(graph, d)["passed"])

    def test_sample_stratified_reproducible(self):
        graph = self.example()
        first = stratified_sample(graph.edges.values())
        second = stratified_sample(reversed(list(graph.edges.values())))
        self.assertEqual([e.id for e in first], [e.id for e in second])
        self.assertEqual({e.relation for e in first[:2]}, {"PERFORMED", "PRODUCED"})

    def test_duplicate_review_and_changed_evidence_rejected(self):
        graph = self.example()
        with tempfile.TemporaryDirectory() as d:
            create_review(graph, d, "test")
            rows = read_csv(Path(d) / "manual_review.csv")
            rows[0]["evidence"] = "changed"
            write_csv(Path(d) / "manual_review.csv", rows, REVIEW_FIELDS)
            with self.assertRaisesRegex(ValueError, "evidence was edited"):
                evaluate_review(graph, d)
            rows[0] = rows[1]
            write_csv(Path(d) / "manual_review.csv", rows, REVIEW_FIELDS)
            with self.assertRaisesRegex(ValueError, "sample changed"):
                evaluate_review(graph, d)

    def test_label_requires_human_fields(self):
        graph = self.example()
        with tempfile.TemporaryDirectory() as d:
            create_review(graph, d, "test")
            rows = read_csv(Path(d) / "manual_review.csv")
            rows[0]["label"] = "correct"
            write_csv(Path(d) / "manual_review.csv", rows, REVIEW_FIELDS)
            with self.assertRaisesRegex(ValueError, "reviewer"):
                evaluate_review(graph, d)
