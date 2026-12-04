#!/usr/bin/env python3
"""Rebuild v6.1 from immutable v5/v6 snapshots and cached Wikipedia revisions."""
import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.competition_v6 import Season, parse_rap_overview, parse_sayhi_season
from vietmusicgraph.http import APIError
from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.roles_v6 import load_role_priors
from vietmusicgraph.usage import UsagePolicy
from vietmusicgraph.v61_pipeline import V61Preview
from vietmusicgraph.wiki_adapter import WikipediaWikidataAdapter


class CacheOnlyHTTP:
    retries = 0
    max_wait = 0
    stats = {"requests": 0}

    def json(self, method, url, **kwargs):
        raise APIError("offline_cache_miss")


class CachedIdentityResolver:
    def __init__(self, adapter):
        self.adapter = adapter
        self.cache_misses = 0
        self.source_failures = []

    def _miss(self, exc):
        self.cache_misses += 1
        if exc.category != "offline_cache_miss":
            if exc.category in {"rate_limited", "retry_after_exceeds_budget", "connection_error",
                                "tls_error", "proxy_error", "quota_exceeded"}:
                # Continue serving cached responses, but stop live requests.
                offline = CacheOnlyHTTP()
                self.adapter.http = offline
                self.adapter.wikipedia.http = offline
            failure = {"category": exc.category, "http_status": exc.status,
                       "source_host": exc.host, "retry_after_seconds": exc.retry_after_seconds}
            if failure not in self.source_failures:
                self.source_failures.append(failure)

    def wikipedia_candidates(self, title):
        try:
            candidates = self.adapter.wikipedia_candidates(title)
        except APIError as exc:
            self._miss(exc)
            return []
        # A QID cannot be accepted as an Artist identity without inspecting its entity.
        checked = []
        for candidate in candidates:
            if candidate.get("wikidata_qid"):
                try:
                    self.adapter.get_wikidata_entity(candidate["wikidata_qid"])
                except APIError as exc:
                    self._miss(exc)
                    continue
            checked.append(candidate)
        return checked

    def get_wikidata_entity(self, qid):
        return self.adapter.get_wikidata_entity(qid)


def write_csv(path, rows):
    rows = list(rows)
    columns = sorted({key for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as file:
        if not columns:
            return
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
                             for key, value in row.items()})


def load_baselines():
    v5_dir = ROOT / "data/runs/v5-preview-001"
    v6_dir = ROOT / "data/runs/v6-preview-001"
    v5 = json.loads((v5_dir / "state.json").read_text(encoding="utf-8"))
    v6 = json.loads((v6_dir / "preview.json").read_text(encoding="utf-8"))
    metrics = json.loads((v6_dir / "metrics.json").read_text(encoding="utf-8"))
    receipt = json.loads((v6_dir / "import_receipt.json").read_text(encoding="utf-8"))
    if (len(v5["nodes"]), len(v5["edges"])) != (1980, 2409):
        raise ValueError("V5 baseline count changed")
    if (len(v6["nodes"]), len(v6["edges"])) != (1248, 1004) or metrics["stop_reason"] != "competition_enrichment_completed":
        raise ValueError("V6 baseline is not accepted live run")
    if (receipt.get("nodes"), receipt.get("edges")) != (1248, 1004):
        raise ValueError("V6 import receipt mismatch")
    catalog = list(csv.DictReader((v6_dir / "catalog_associations.csv").open(encoding="utf-8", newline="")))
    return v5, v6, metrics, catalog


def load_cached_facts(wiki, v6_metrics):
    seasons = []
    for row in v6_metrics["competitions"]:
        qid = row["id"].rsplit(":", 1)[-1]
        seasons.append(Season(qid, row["series_name"], row["season"], row.get("year"),
                              row["series_name"], None, [], 0))
    rap_page = wiki.get_wikipedia_page("Rap Việt")
    sayhi_page = wiki.get_wikipedia_page('Anh trai "say hi" (mùa 1)')
    review_rows = []
    rap = parse_rap_overview(rap_page, seasons, review_rows=review_rows)
    sayhi = [parse_sayhi_season(sayhi_page, season) for season in seasons
             if season.series_name == "Anh Trai Say Hi" and season.season == 1]
    return rap + [fact for group in sayhi for fact in group], review_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v6.1-preview-001")
    parser.add_argument("--max-nodes", type=int, default=2200)
    parser.add_argument("--import-neo4j", action="store_true")
    parser.add_argument("--resolve-online", action="store_true",
                        help="Query only missing Competition Artist identities after using cached pages/entities")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", args.run_id):
        parser.error("Invalid run ID")
    load_dotenv(ROOT / ".env", override=False)
    policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
    policy.require("wikipedia", "kg_storage")
    policy.require("wikidata", "kg_storage")
    v5, v6, v6_metrics, catalog = load_baselines()
    graph = V61Preview(v5, v6, v6_metrics, catalog,
                       load_role_priors(ROOT / "config/role_priors_v6.csv"),
                       run_id=args.run_id, max_nodes=args.max_nodes)
    if args.resolve_online:
        from vietmusicgraph.http import HTTPClient
        from vietmusicgraph.itunes import RateLimiter
        limiter = RateLimiter(ROOT / "data/discovery/wiki-rate.state", requests_per_minute=6)
        wiki_http = HTTPClient(timeout=12, retries=2, max_wait=300, request_budget=60,
                               before_request=limiter.acquire)
    else:
        wiki_http = CacheOnlyHTTP()
    wiki = WikipediaWikidataAdapter(http=wiki_http,
                                    cache_dir=ROOT / "data/discovery/wiki_v6", max_requests=200)
    facts, merged_rows = load_cached_facts(wiki, v6_metrics)
    resolver = CachedIdentityResolver(wiki)
    graph.add_competition_facts(facts, resolver)
    graph.graph.review_queue.extend(merged_rows)
    graph.restore_catalog_songs()
    out = ROOT / "data/runs" / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    preview = graph.preview()
    if (out / "import_receipt.json").exists() and (out / "preview.json").exists():
        prior = json.loads((out / "preview.json").read_text(encoding="utf-8"))
        if prior != preview:
            parser.error("This run was already imported with different data; choose a new run ID")
    metrics = graph.metrics()
    metrics["api_calls_actual"] = {"wikipedia_wikidata_http": wiki_http.stats["requests"], "itunes": 0}
    metrics["source_failures"] = resolver.source_failures
    metrics["competition_merged_rows_pending_review"] = len(merged_rows)
    metrics["identity_mode"] = "cache_then_online" if args.resolve_online else "cache_only"
    if resolver.source_failures:
        metrics["status"] = "cache_rebuild_completed_online_resolution_incomplete"
    metrics["baseline_v5"] = {"nodes": 1980, "edges": 2409}
    metrics["baseline_v6"] = {"nodes": 1248, "edges": 1004}
    metrics["bfs_reused_checkpoint"] = {
        "v5_visited_artists": len(v5["visited_artist_ids"]),
        "v5_frontier_remaining": len(v5["frontier"]),
        "v5_frontier_by_depth": dict(Counter(str(item.get("depth", 0)) for item in v5["frontier"])),
        "competition_artist_queue_remaining": v6_metrics["competition_bfs_queue"],
        "v61_catalog_feature_paths": metrics["catalog_feature_discovery_paths"],
        "new_discography_crawls": 0,
    }
    atomic_json(out / "metrics.json", metrics)
    atomic_json(out / "preview.json", preview)
    write_csv(out / "catalog_associations.csv", graph.catalog)
    write_csv(out / "review_queue.csv", graph.graph.review_queue)
    write_csv(out / "discovery_paths.csv", graph.discovery_paths())
    write_csv(out / "v5_discovery_paths.csv", list(csv.DictReader(
        (ROOT / "data/runs/v5-preview-001/discovery_paths.csv").open(encoding="utf-8", newline=""))))
    write_csv(out / "competition_discovery_paths.csv", list(csv.DictReader(
        (ROOT / "data/runs/v6-preview-001/discovery_paths.csv").open(encoding="utf-8", newline=""))))
    write_csv(out / "bfs_queue.csv", [{"artist_id": item["artist_id"], "depth": item.get("depth"),
                                      "stage": item.get("stage"), "discovery_source": item.get("discovery_source"),
                                      "discovery_path": item.get("discovery_path"), "status": "checkpoint_reused_not_crawled"}
                                     for item in v5["frontier"]])
    write_csv(out / "competition_candidates.csv", facts)
    atomic_json(out / "checkpoint.json", {"run_id": args.run_id, "stage": "cache_rebuild_completed",
                                         "v5_checkpoint": "data/runs/v5-preview-001/state.json",
                                         "v5_frontier_depths": sorted({x.get("depth", 0) for x in v5["frontier"]}),
                                         "v5_queued_artist_ids": len(v5["queued_artist_ids"]),
                                         "v6_competition_bfs_queue": v6_metrics["competition_bfs_queue"]})
    if args.import_neo4j:
        if resolver.source_failures:
            metrics["neo4j_import"] = {"status": "not_imported", "reason": "source_resolution_incomplete"}
            atomic_json(out / "metrics.json", metrics)
            parser.exit(2, "V6.1 export complete; source resolution incomplete. No import claimed.\n")
        user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
            parser.error("Neo4j credentials missing; files were exported without import")
        from neo4j import GraphDatabase
        from neo4j.exceptions import AuthError, ServiceUnavailable
        try:
            with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                                      connection_timeout=8) as driver:
                driver.verify_connectivity()
                receipt = import_private_preview(driver, preview,
                                                 database=os.getenv("NEO4J_DATABASE") or "neo4j")
        except (ServiceUnavailable, AuthError) as exc:
            reason = ("dns_before_authentication" if "DNS resolve" in str(exc)
                      else "authentication_failed" if isinstance(exc, AuthError)
                      else "neo4j_service_unavailable")
            metrics["neo4j_import"] = {"status": "not_imported", "reason": reason}
            atomic_json(out / "metrics.json", metrics)
            parser.exit(2, f"V6.1 export complete; Neo4j {reason}. No import claimed.\n")
        atomic_json(out / "import_receipt.json", receipt)
        metrics["neo4j"] = receipt
        atomic_json(out / "metrics.json", metrics)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
