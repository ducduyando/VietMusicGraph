#!/usr/bin/env python3
"""Bounded source preflight/search assessment; never crawl catalogues or merge IDs."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import time
from urllib.parse import urlparse

import requests
from _bootstrap import ROOT, setup
from vietmusicgraph.graph import read_csv, write_csv

SOURCES = {
    "wikidata": ("https://www.wikidata.org/w/api.php", {"action": "wbsearchentities", "search": "Mỹ Tâm", "language": "vi", "limit": 1, "format": "json"}, "search"),
    "wikidata_query": ("https://query.wikidata.org/sparql", {"query": "ASK WHERE {}", "format": "json"}, "boolean"),
    "musicbrainz": ("https://musicbrainz.org/ws/2/artist", {"query": 'artist:"Mỹ Tâm"', "limit": 1, "fmt": "json"}, "artists"),
    "wikipedia": ("https://vi.wikipedia.org/w/api.php", {"action": "query", "titles": "Mỹ Tâm", "prop": "pageprops", "format": "json", "formatversion": 2}, "query"),
}


class AssessmentHTTP:
    def __init__(self, user_agent, *, timeout=8):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept": "application/json"})
        self.timeout = timeout
        self.last_mb_request = 0

    def get(self, url, params):
        if urlparse(url).hostname == "musicbrainz.org":
            wait = 1.1 - (time.monotonic() - self.last_mb_request)
            if wait > 0:
                time.sleep(wait)
            self.last_mb_request = time.monotonic()
        response = self.session.get(url, params=params, timeout=self.timeout, allow_redirects=False)
        if response.status_code != 200:
            return {"status": {401: "authentication_error", 403: "permission_or_access_denied", 429: "rate_limited", 503: "service_unavailable_or_throttled"}.get(response.status_code, "http_error"),
                    "http_status": response.status_code, "retry_after_present": "Retry-After" in response.headers}, None
        try:
            data = response.json()
        except ValueError:
            return {"status": "invalid_json", "http_status": 200}, None
        if not isinstance(data, dict) or "error" in data:
            return {"status": "api_error_or_schema_error", "http_status": 200}, None
        return {"status": "reachable_json", "http_status": 200}, data


def safe_get(http, url, params):
    try:
        return http.get(url, params)
    except requests.exceptions.SSLError:
        return {"status": "tls_error"}, None
    except requests.exceptions.Timeout:
        return {"status": "timeout"}, None
    except requests.exceptions.RequestException:
        return {"status": "connection_error"}, None


def preflight(http):
    results = {}
    for source, (url, params, expected) in SOURCES.items():
        host = urlparse(url).hostname
        try:
            socket.getaddrinfo(host, 443)
            dns = "passed"
        except socket.gaierror:
            dns = "resolver_failed_in_runtime"
        result, data = safe_get(http, url, params)
        expected_type = bool if expected == "boolean" else dict if expected == "query" else list
        schema_valid = data is not None and isinstance(data.get(expected), expected_type)
        result.update(host=host, dns=dns, schema_valid=schema_valid, public_read_auth="not_required",
                      root_cause="not_determined" if result["status"] == "connection_error" else "see_status")
        result["ready_for_bounded_search"] = result["status"] == "reachable_json" and schema_valid
        results[source] = result
    return results


def search_candidates(http, source, seed):
    url = SOURCES[source][0]
    if source == "wikidata":
        params = {"action": "wbsearchentities", "search": seed["name"], "language": "vi", "uselang": "vi", "limit": 5, "format": "json"}
        result, data = safe_get(http, url, params)
        found = [{"id": c.get("id"), "name": c.get("label"), "description": c.get("description")}
                 for c in data.get("search", [])] if data else None
    elif source == "musicbrainz":
        escaped = seed["name"].replace("\\", "\\\\").replace('"', '\\"')
        result, data = safe_get(http, url, {"query": f'artist:"{escaped}"', "limit": 5, "fmt": "json"})
        found = [{"id": c.get("id"), "name": c.get("name"), "disambiguation": c.get("disambiguation"), "country": c.get("country"), "type": c.get("type")}
                 for c in data.get("artists", [])] if data else None
    else:
        result, data = safe_get(http, url, {"action": "query", "titles": seed["wikipedia_title"], "prop": "pageprops", "redirects": 1, "format": "json", "formatversion": 2})
        found = [{"id": c.get("pageid"), "name": c.get("title"), "qid": c.get("pageprops", {}).get("wikibase_item"),
                  "disambiguation": "disambiguation" in c.get("pageprops", {})}
                 for c in data.get("query", {}).get("pages", []) if "missing" not in c] if data else None
    if data is None:
        return result["status"], None
    return ("unverified_candidates" if found else "no_candidates_in_bounded_search"), found


def assess(http, seeds):
    diagnostics = preflight(http)
    rows, candidates = [], []
    ready = {source: diagnostics[source]["ready_for_bounded_search"] for source in ["wikidata", "musicbrainz", "wikipedia"]}
    failure_reasons = {source: diagnostics[source]["status"] for source in ready}
    for seed in seeds:
        for source in ["wikidata", "musicbrainz", "wikipedia", "official", "spotify"]:
            row = {"seed_id": seed["seed_id"], "artist": seed["name"], "source": source,
                   "status": "", "candidate_count": "", "verified_id": "", "recordings": "", "albums": "", "accepted_edges": "",
                   "coverage_measured": False, "note": ""}
            if source == "spotify":
                row.update(status="disabled_policy", note="No Spotify requests or content persistence")
            elif source == "official":
                row.update(status="source_not_selected", note="Requires source registry and usage-rights review")
            elif not ready[source]:
                row.update(status="blocked_network_or_api", note=failure_reasons[source])
            else:
                status, found = search_candidates(http, source, seed)
                row["status"] = status
                if found is not None:
                    row["candidate_count"] = len(found)
                    row["note"] = "Top 5 candidates only; aliases/full identity/catalogue coverage not yet assessed"
                    candidates.append({"seed_id": seed["seed_id"], "source": source, "candidates": found})
                else:
                    ready[source] = False  # Stop the source after a failure; never amplify 429/503.
                    failure_reasons[source] = status
                    row["note"] = "Search failed; remaining seed searches for this source suspended"
            rows.append(row)
    return diagnostics, rows, candidates


def main():
    setup()
    import os
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="source-assessment-001")
    args = parser.parse_args()
    if not args.run_id or Path(args.run_id).name != args.run_id or args.run_id in {".", ".."}:
        parser.error("run-id must be a simple new directory name")
    output = ROOT / "reports" / args.run_id
    output.mkdir(exist_ok=False)
    http = AssessmentHTTP(os.environ.get("WIKIPEDIA_USER_AGENT", "VietMusicGraph/0.1 (local bounded source assessment)"))
    diagnostics, rows, candidates = assess(http, read_csv(ROOT / "config/seed_artists.csv"))
    write_csv(output / "seed_coverage.csv", rows, list(rows[0]))
    result = {"observed_at": datetime.now(timezone.utc).isoformat(), "seed_count": 16,
              "scope": "preflight and bounded identity candidates only; no catalogue crawl or accepted graph facts",
              "diagnostics": diagnostics, "catalogue_coverage_measured": False,
              "coverage_unknown_is_not_absent": True}
    (output / "connectivity.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "identity_candidates.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), **result}, ensure_ascii=False, indent=2))
    return 0 if all(diagnostics[s]["ready_for_bounded_search"] for s in ["wikidata", "musicbrainz"]) else 2


if __name__ == "__main__":
    raise SystemExit(main())
