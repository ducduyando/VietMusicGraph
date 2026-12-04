"""Independent DNS + HTTPS observations, without printing proxy URLs or secrets."""
from datetime import datetime, timezone
import importlib.util
import os
import platform
import socket
import requests

TARGETS = {
    "itunes": ("itunes.apple.com", "https://itunes.apple.com/search?term=Wxrdie&country=VN&media=music&entity=musicArtist&limit=1"),
    "wikipedia": ("vi.wikipedia.org", "https://vi.wikipedia.org/w/api.php?action=query&format=json&titles=VietMusicGraph"),
    "wikidata": ("www.wikidata.org", "https://www.wikidata.org/w/api.php?action=wbsearchentities&search=Wxrdie&language=vi&limit=1&format=json"),
    "wikidata_query": ("query.wikidata.org", "https://query.wikidata.org/sparql?query=ASK%20WHERE%20%7B%7D&format=json"),
}


def check_network(*, timeout=8, session=None, user_agent="VietMusicGraph/0.3 (local connectivity diagnostic)", itunes_limiter=None):
    session = session or requests.Session()
    result = {"observed_at": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(), "targets": {},
              "proxy_config_present": any(os.getenv(k) for k in ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"]),
              "neo4j_driver_available": importlib.util.find_spec("neo4j") is not None}
    for source, (host, url) in TARGETS.items():
        record = {"host": host, "dns": "not_tested", "tls": "not_established", "http_status": None,
                  "status": "not_tested", "credentials_validity": "not_established"}
        try:
            socket.getaddrinfo(host, 443)
            record["dns"] = "passed"
        except socket.gaierror:
            record["dns"] = "resolver_failed_in_runtime"
        try:
            # Public endpoints only. No credentials are sent.
            if source == "itunes" and itunes_limiter:
                itunes_limiter.acquire()
            response = session.get(url, timeout=timeout, headers={"User-Agent": user_agent}, allow_redirects=False)
            code = response.status_code
            record.update(http_status=code, tls="https_response_observed",
                          status={401: "http_401_auth_required", 403: "http_403_access_denied", 429: "http_429_rate_limited"}.get(code, "reachable" if code == 200 else "http_error"),
                          retry_after_present="Retry-After" in response.headers)
            response.close()  # Never read/store catalog response bodies in diagnostics.
        except requests.exceptions.ProxyError:
            record["status"] = "proxy_error"
        except requests.exceptions.SSLError:
            record.update(status="tls_error", tls="failed")
        except requests.exceptions.Timeout:
            record["status"] = "timeout"
        except requests.exceptions.ConnectionError:
            record["status"] = "connection_error"
        except requests.exceptions.RequestException:
            record["status"] = "request_error"
        record["root_cause"] = "not_determined; DNS/proxy/routing/sandbox may contribute" if record["http_status"] is None else "see_http_status; public unauthenticated endpoint"
        result["targets"][source] = record
    return result
