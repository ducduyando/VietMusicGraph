"""Record observations without claiming to identify an unobservable root cause."""
from datetime import datetime, timezone
import importlib.util
import os
import platform
import socket
import requests
from .http import APIError, HTTPClient
from .spotify import SpotifyClient
from .policy import SPOTIFY_GRAPH_REASON


def diagnose(*, offline=False, timeout=8):
    result = {"observed_at": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
              "platform": platform.platform(), "network": {},
              "credentials_present": {k: bool(os.getenv(k)) for k in ["SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET",
                  "SPOTIFY_ACCESS_TOKEN", "NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD"]},
              "dependencies": {m: importlib.util.find_spec(m) is not None for m in ["requests", "pandas", "bs4", "yaml", "neo4j"]}}
    targets = {
        "accounts.spotify.com": "https://accounts.spotify.com/api/token",
        "api.spotify.com": "https://api.spotify.com/v1/artists/invalid",
        "vi.wikipedia.org": "https://vi.wikipedia.org/w/api.php?action=query&format=json&titles=VietMusicGraph",
    }
    for host, url in targets.items():
        if offline:
            result["network"][host] = {"dns": "not_attempted_offline", "https": "not_attempted_offline"}
            continue
        record = {}
        try:
            # getaddrinfo is an OS resolver observation, not a test of external DNS infrastructure.
            record["resolved_addresses"] = sorted({x[4][0] for x in socket.getaddrinfo(host, 443)})
            record["dns"] = "passed"
        except socket.gaierror:
            record["dns"] = "resolver_failed_in_runtime"
        try:
            response = requests.get(url, timeout=timeout, allow_redirects=False)
            record.update(https="reachable", http_status=response.status_code)
            # 401 proves HTTPS worked; it does not establish authenticated access.
        except requests.exceptions.SSLError:
            record["https"] = "tls_error"
        except requests.exceptions.Timeout:
            record["https"] = "timeout"
        except requests.exceptions.RequestException:
            record["https"] = "connection_error"
        record["root_cause"] = "not_determined; sandbox/proxy/routing/resolver may contribute"
        result["network"][host] = record
    if offline:
        auth = "not_attempted_offline"
    elif not (os.getenv("SPOTIFY_ACCESS_TOKEN") or (os.getenv("SPOTIFY_CLIENT_ID") and os.getenv("SPOTIFY_CLIENT_SECRET"))):
        auth = "missing_credentials"
    else:
        try:
            SpotifyClient(http=HTTPClient(timeout=timeout, retries=0)).authenticate()
            auth = "passed_token_only"
        except APIError as exc:
            auth = exc.category
    result["spotify"] = {"authentication": auth, "metadata_endpoints": "not_tested_policy_block",
                         "response_schema": "not_tested_live", "rate_limits": "not_tested_live_no_stress_test",
                         "graph_ingestion": "blocked_policy", "reason": SPOTIFY_GRAPH_REASON}
    result["neo4j"] = {"status": "not_attempted_offline" if offline else "not_attempted",
                      "credentials_complete": all(os.getenv(k) for k in ["NEO4J_URI", "NEO4J_PASSWORD"]) and
                                               bool(os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER"))}
    return result
