import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import assess_legacy_sources as assessment


class SourceAssessmentTests(unittest.TestCase):
    def seeds(self):
        return [{"seed_id": f"test-{i}", "name": f"Test Artist {i}", "wikipedia_title": f"Test Artist {i}"} for i in range(16)]

    def test_failed_preflight_does_not_search_or_report_zero_coverage(self):
        diagnostics = {s: {"ready_for_bounded_search": False, "status": "connection_error"} for s in assessment.SOURCES}
        with patch.object(assessment, "preflight", return_value=diagnostics), patch.object(assessment, "search_candidates") as search:
            _, rows, candidates = assessment.assess(Mock(), self.seeds())
        search.assert_not_called()
        self.assertEqual(len(rows), 80)
        self.assertFalse(candidates)
        self.assertTrue(all(r["recordings"] == "" and r["accepted_edges"] == "" and not r["coverage_measured"] for r in rows))

    def test_rate_limit_suspends_source_for_remaining_seeds(self):
        diagnostics = {s: {"ready_for_bounded_search": s == "musicbrainz", "status": "reachable_json"} for s in assessment.SOURCES}
        with patch.object(assessment, "preflight", return_value=diagnostics), patch.object(assessment, "search_candidates", return_value=("rate_limited", None)) as search:
            _, rows, _ = assessment.assess(Mock(), self.seeds())
        search.assert_called_once()
        mb_rows = [r for r in rows if r["source"] == "musicbrainz"]
        self.assertEqual(mb_rows[0]["status"], "rate_limited")
        self.assertTrue(all(r["note"] == "rate_limited" for r in mb_rows[1:]))

    def test_empty_bounded_search_is_not_catalogue_absence(self):
        http = Mock()
        http.get.return_value = ({"status": "reachable_json"}, {"artists": []})
        status, candidates = assessment.search_candidates(http, "musicbrainz", self.seeds()[0])
        self.assertEqual(status, "no_candidates_in_bounded_search")
        self.assertEqual(candidates, [])
