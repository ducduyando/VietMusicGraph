from pathlib import Path
import unittest
from unittest.mock import Mock
from vietmusicgraph.fixtures import load_fixture_graph
from vietmusicgraph.graph import import_graph
from vietmusicgraph.models import Graph


class ImportTests(unittest.TestCase):
    def test_empty_graph_rejected_before_connection(self):
        driver = Mock()
        with self.assertRaisesRegex(ValueError, "empty graph"):
            import_graph(driver, Graph(), run_id="test")
        driver.session.assert_not_called()

    def test_fixture_import_requires_explicit_option(self):
        graph, _ = load_fixture_graph(Path(__file__).parent / "fixtures")
        driver = Mock()
        with self.assertRaisesRegex(ValueError, "allow-fixtures"):
            import_graph(driver, graph, run_id="test")
        driver.session.assert_not_called()

    def test_import_contract_labels_merge_run_scope_and_counts(self):
        graph, _ = load_fixture_graph(Path(__file__).parent / "fixtures")
        driver, session, tx = Mock(), Mock(), Mock()
        driver.session.return_value.__enter__ = Mock(return_value=session)
        driver.session.return_value.__exit__ = Mock(return_value=False)
        def run(query, **params):
            result = Mock()
            if "AS imported" in query:
                result.single.return_value = {"imported": len(params["rows"])}
            elif "AS tagged" in query:
                result.single.return_value = {"nodes": 0, "tagged": 0, "hashes": []}
            return result
        tx.run.side_effect = run
        session.execute_write.side_effect = lambda callback: callback(tx)
        session.run.return_value.single.return_value = {"nodes": len(graph.nodes), "edges": len(graph.edges)}
        result = import_graph(driver, graph, run_id="fixture-test", allow_fixtures=True)
        self.assertEqual(result["status"], "imported_and_count_checked")
        self.assertTrue(all(call.kwargs["run_id"] == "fixture-test" for call in tx.run.call_args_list))
        self.assertTrue(all("MERGE" in call.args[0] and "VMGSmoke" in call.args[0]
                            for call in tx.run.call_args_list if "UNWIND" in call.args[0]))

    def test_changed_dataset_for_existing_run_rejected(self):
        graph, _ = load_fixture_graph(Path(__file__).parent / "fixtures")
        driver, session, tx = Mock(), Mock(), Mock()
        driver.session.return_value.__enter__ = Mock(return_value=session)
        driver.session.return_value.__exit__ = Mock(return_value=False)
        tx.run.return_value.single.return_value = {"nodes": 11, "tagged": 11, "hashes": ["different"]}
        session.execute_write.side_effect = lambda callback: callback(tx)
        with self.assertRaisesRegex(ValueError, "different/unversioned"):
            import_graph(driver, graph, run_id="fixture-test", allow_fixtures=True)
        self.assertEqual(tx.run.call_count, 1)
