"""Read-only Neo4j diagnosis. Never expose URI credentials or driver messages."""

import importlib.util
import socket
import ssl
from urllib.parse import urlsplit


def check_neo4j(env, *, driver_factory=None):
    uri = env.get("NEO4J_URI", "")
    username = env.get("NEO4J_USERNAME") or env.get("NEO4J_USER")
    password = env.get("NEO4J_PASSWORD")
    database = env.get("NEO4J_DATABASE") or "neo4j"
    result = {
        "credentials_complete": bool(uri and username and password),
        "dns": "not_attempted",
        "tcp": "not_attempted",
        "tls": "not_attempted",
        "authentication": "not_attempted",
        "query": "not_attempted",
        "writes_performed": False,
        "driver_installed": driver_factory is not None or importlib.util.find_spec("neo4j") is not None,
    }
    if not result["credentials_complete"]:
        return {**result, "status": "missing_configuration"}
    try:
        parsed = urlsplit(uri)
        host, port = parsed.hostname, parsed.port or 7687
        if not host or parsed.scheme not in {"neo4j", "neo4j+s", "neo4j+ssc", "bolt", "bolt+s", "bolt+ssc"}:
            return {**result, "status": "invalid_uri"}
    except ValueError:
        return {**result, "status": "invalid_uri"}
    try:
        socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        result["dns"] = "ok"
    except socket.gaierror:
        return {**result, "dns": "resolution_failed", "status": "blocked_before_authentication"}
    try:
        with socket.create_connection((host, port), timeout=8) as raw:
            result["tcp"] = "ok"
            if parsed.scheme.endswith("+s"):
                with ssl.create_default_context().wrap_socket(raw, server_hostname=host):
                    result["tls"] = "ok"
            else:
                result["tls"] = "deferred_to_driver" if parsed.scheme.endswith("+ssc") else "not_requested"
    except ssl.SSLError:
        return {**result, "tls": "failed", "status": "tls_error"}
    except TimeoutError:
        return {**result, "status": "connection_timeout"}
    except OSError:
        return {**result, "status": "tcp_error"}
    if not result["driver_installed"]:
        return {**result, "status": "driver_missing"}
    if driver_factory is None:
        from neo4j import GraphDatabase

        driver_factory = GraphDatabase.driver
    try:
        with driver_factory(
            uri, auth=(username, password), connection_timeout=8, max_transaction_retry_time=8
        ) as driver:
            driver.verify_connectivity()
            # Authentication is confirmed only after an authenticated query succeeds.
            with driver.session(database=database, default_access_mode="READ") as session:
                record = session.run("RETURN 1 AS ok").single()
                if record is None or record["ok"] != 1:
                    return {**result, "status": "unexpected_query_result"}
                result.update(authentication="ok", query="ok", status="connected_read_query_verified")
    except Exception as exc:
        name = type(exc).__name__
        result["error_type"] = name
        if name in {"AuthError", "TokenExpired"}:
            result.update(authentication="failed", status="authentication_error")
        elif name in {"Forbidden", "DatabaseNotFound"}:
            result["status"] = "database_or_permission_error"
        else:
            result["status"] = "driver_connection_or_query_error"
    return result
