import json
import socket
import unittest
from unittest.mock import Mock, patch

from vietmusicgraph.knowledge_graph.neo4j_diagnostics import check_neo4j


class Neo4jDiagnosticTests(unittest.TestCase):
    env = {
        "NEO4J_URI": "neo4j://synthetic.invalid:7687",
        "NEO4J_USERNAME": "synthetic-user",
        "NEO4J_PASSWORD": "synthetic-secret",
    }

    def test_dns_failure_never_claims_bad_credentials_or_calls_driver(self):
        factory = Mock()
        with patch(
            "vietmusicgraph.knowledge_graph.neo4j_diagnostics.socket.getaddrinfo",
            side_effect=socket.gaierror(8, "synthetic DNS failure"),
        ):
            result = check_neo4j(self.env, driver_factory=factory)
        self.assertEqual(result["dns"], "resolution_failed")
        self.assertEqual(result["authentication"], "not_attempted")
        factory.assert_not_called()
        self.assertNotIn("synthetic-secret", json.dumps(result))

    def test_success_requires_authenticated_read_query_and_performs_no_writes(self):
        factory, driver, session = Mock(), Mock(), Mock()
        factory.return_value.__enter__ = Mock(return_value=driver)
        factory.return_value.__exit__ = Mock(return_value=False)
        driver.session.return_value.__enter__ = Mock(return_value=session)
        driver.session.return_value.__exit__ = Mock(return_value=False)
        session.run.return_value.single.return_value = {"ok": 1}
        connection = Mock()
        connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False)
        with (
            patch("vietmusicgraph.knowledge_graph.neo4j_diagnostics.socket.getaddrinfo"),
            patch(
                "vietmusicgraph.knowledge_graph.neo4j_diagnostics.socket.create_connection",
                return_value=connection,
            ),
        ):
            result = check_neo4j(self.env, driver_factory=factory)
        self.assertEqual(result["status"], "connected_read_query_verified")
        session.run.assert_called_once_with("RETURN 1 AS ok")
        self.assertFalse(result["writes_performed"])
        self.assertNotIn("synthetic-secret", json.dumps(result))

    def test_driver_error_message_is_never_exposed(self):
        factory = Mock(side_effect=RuntimeError("synthetic-secret URI/password"))
        connection = Mock()
        connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False)
        with (
            patch("vietmusicgraph.knowledge_graph.neo4j_diagnostics.socket.getaddrinfo"),
            patch(
                "vietmusicgraph.knowledge_graph.neo4j_diagnostics.socket.create_connection",
                return_value=connection,
            ),
        ):
            result = check_neo4j(self.env, driver_factory=factory)
        self.assertEqual(result["status"], "driver_connection_or_query_error")
        self.assertNotIn("synthetic-secret", json.dumps(result))
