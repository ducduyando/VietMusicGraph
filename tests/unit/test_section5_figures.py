"""Synthetic coverage for Section 5 figure data selection and denominators."""

from decimal import Decimal
from importlib.util import find_spec
import unittest

if find_spec("matplotlib") is None:
    raise unittest.SkipTest("Section 5 exports require the visualization extra")

from vietmusicgraph.visualization import section5_figures as figures


class Section5FigureDataTests(unittest.TestCase):
    def test_micro_f1_selects_only_the_requested_matching_mode_and_averaging(self):
        rows = [
            {"pipeline": pipeline, "task": task, "matching": "mention", "averaging": "micro", "f1": score}
            for (pipeline, score) in zip(figures.PIPELINES, ("0.123456", "0.234567"), strict=True)
            for task, _ in figures.TASKS
        ]
        rows.extend(
            [
                {**rows[0], "averaging": "macro", "f1": "0.999"},
                {**rows[0], "matching": "linked_entity", "f1": "0.999"},
                {**rows[0], "pipeline": "before_rule", "f1": "0.999"},
            ]
        )
        self.assertEqual(figures.mention_f1(rows), [(Decimal("12.345600"), Decimal("23.456700"))] * 3)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            figures.mention_f1([*rows, rows[0]])

    def test_graph_counts_uses_e0_and_reports_absent_predicates_as_zero(self):
        baseline = dict.fromkeys(figures.PREDICATES, "0")
        baseline.update(configuration="E0", source_increment="G0", COACHED_BY="3")
        another_baseline = {
            **baseline,
            "configuration": "E1",
            "source_increment": "infobox",
            "COACHED_BY": "9",
        }
        summary = {
            "snapshot": figures.FINAL_SNAPSHOT,
            "graph": {
                "edges": 11,
                "edges_by_relation": {"COACHED_BY": 3, "SIGNED_TO_LABEL": 5, "MANAGED_BY": 3},
            },
        }
        pairs = dict(
            zip(figures.PREDICATES, figures.graph_counts([another_baseline, baseline], summary), strict=True)
        )
        self.assertEqual(pairs["COACHED_BY"], (3, 3))
        self.assertEqual(pairs["CO_FOUNDED_GROUP_WITH"], (0, 0))
        self.assertEqual(pairs["SIGNED_TO_LABEL"], (0, 5))
        self.assertEqual(pairs["MANAGED_BY"], (0, 3))

    def test_outcome_denominator_uses_outcomes_instead_of_windows(self):
        summary = {"windows": 500, "validation": dict.fromkeys(figures.OUTCOMES, 1)}
        summary["validation"]["unlinked_or_ambiguous"] = 9
        ranked, total = figures.outcome_counts(summary)
        self.assertEqual(ranked[0], ("unlinked_or_ambiguous", 9))
        self.assertEqual(total, 13)
        self.assertEqual(len(ranked), 5)
