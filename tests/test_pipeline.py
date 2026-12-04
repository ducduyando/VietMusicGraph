import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from vietmusicgraph.legacy_pipeline import run_smoke

ROOT = Path(__file__).resolve().parents[1]


class PipelineTests(unittest.TestCase):
    def test_offline_end_to_end_no_network(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copytree(ROOT / "config", root / "config")
            shutil.copytree(ROOT / "tests/fixtures", root / "tests/fixtures")
            with patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network call")):
                output, metrics = run_smoke(root, mode="offline")
            for name in ["nodes.csv", "edges.csv", "metrics.json", "manual_review.csv", "smoke_report.md", "environment.json"]:
                self.assertTrue((output / name).is_file())
            self.assertFalse(metrics["live_smoke_passed"])
            self.assertEqual(metrics["fixture_edges"], metrics["total_edges"])
            self.assertFalse(metrics["manual_precision"]["passed"])
            with self.assertRaises(FileExistsError):
                run_smoke(root, mode="offline")

    def test_live_network_failure_exports_empty_not_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copytree(ROOT / "config", root / "config")
            from vietmusicgraph.diagnostics import diagnose
            diagnostics = diagnose(offline=True)
            for record in diagnostics["network"].values():
                record.update(dns="resolver_failed_in_runtime", https="connection_error")
            with patch("vietmusicgraph.legacy_pipeline.diagnose", return_value=diagnostics):
                output, metrics = run_smoke(root, mode="live")
            self.assertEqual(metrics["total_nodes"], 0)
            self.assertEqual(metrics["total_edges"], 0)
            self.assertEqual(metrics["fixture_nodes"], 0)
            self.assertEqual(metrics["decision"], "STOP")
            self.assertEqual(json.loads((output / "wikipedia_status.json").read_text())["status"], "blocked_network")

    def test_run_id_path_traversal_rejected(self):
        with self.assertRaisesRegex(ValueError, "Invalid run ID"):
            run_smoke(ROOT, run_id="../../outside")
