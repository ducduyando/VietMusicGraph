import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.core.rights import UsageBlocked, UsagePolicy
from vietmusicgraph.knowledge_graph.neo4j import import_rebuild
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run

ROOT = Path(__file__).resolve().parents[2]


class FoundationIntegrationTests(unittest.TestCase):
    def cli(self, *args, expected=0):
        completed = subprocess.run(
            [sys.executable, "-m", "vietmusicgraph.cli", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(completed.returncode, expected, completed.stderr)
        return json.loads(completed.stdout) if expected == 0 else completed.stderr

    def test_replay_resume_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            run = output / "synthetic"
            args = (
                "build",
                "--config",
                "tests/fixtures/pipeline.yaml",
                "--input",
                "tests/fixtures/replay.json",
                "--run-id",
                "synthetic",
                "--output-dir",
                directory,
            )
            self.assertEqual(self.cli(*args, "--dry-run")["status"], "dry_run")
            self.assertEqual(list(output.iterdir()), [])
            self.assertEqual(self.cli(*args, "--max-steps", "1")["status"], "checkpointed")
            self.assertIn("changed", self.cli(*args, "--resume", "--seed", "4", expected=1))
            self.assertEqual(self.cli(*args, "--resume")["status"], "exported")
            manifest = verify_run(run)
            self.assertEqual(
                manifest["record_counts"]["relationships_by_status"],
                {"catalog_discovery": 1, "inferred_candidate": 1, "source_supported_candidate": 1},
            )
            preview = read_preview(run / "preview.json")
            self.assertEqual(preview["nodes"][1]["name"], "Bài hát thử nghiệm")
            self.assertTrue(preview["is_fixture"])
            self.assertIn("complete", self.cli(*args, "--resume", expected=1))
            (run / "nodes.csv").write_text("corrupt", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                verify_run(run)

    def test_neo4j_write_and_independent_readback_contract(self):
        preview = sample_preview()
        driver, write, read = MagicMock(), MagicMock(), MagicMock()
        driver.session.side_effect = [write, read]
        writer = write.__enter__.return_value
        tx = MagicMock()
        writer.execute_write.side_effect = lambda operation: operation(tx)
        tx.run.return_value.single.side_effect = [{"matches": True}, {"count": 0}, {"imported": 1}]
        read.__enter__.return_value.run.return_value.single.return_value = {"nodes": 2, "edges": 1}
        policy = UsagePolicy.load(ROOT / "configs/source_rights.yaml")
        receipt = import_rebuild(driver, preview, policy=policy)
        self.assertEqual(receipt["status"], "imported_and_read_back")
        self.assertEqual(driver.session.call_count, 2)
        self.assertIn("MERGE", tx.run.call_args_list[-1].args[0])
        driver.reset_mock()
        preview["edges"][0]["storage_rights"] = "pending"
        with self.assertRaises(UsageBlocked):
            import_rebuild(driver, preview, policy=policy)
        driver.session.assert_not_called()

    def test_packaged_import_and_audit(self):
        self.assertEqual(self.cli("audit")["verified_registry_files"], 18)
        self.assertEqual(self.cli("baseline")["availability"], "local_research_artifact")
