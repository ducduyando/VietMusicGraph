#!/usr/bin/env python3
"""Build a private v6 role/competition preview from immutable v5 checkpoint."""
import argparse
import csv
import json
import logging
import os
from pathlib import Path
import re
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.competition_v6 import CompetitionEnrichmentAdapter
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.itunes import ITunesAdapter
from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.roles_v6 import load_role_priors
from vietmusicgraph.usage import UsagePolicy
from vietmusicgraph.v6_pipeline import V6Preview
from vietmusicgraph.wiki_adapter import WikipediaWikidataAdapter


def write_csv(path, rows):
    rows = list(rows)
    columns = sorted({k for row in rows for k in row})
    with Path(path).open("w", encoding="utf-8", newline="") as file:
        if not columns:
            file.write("")
            return
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                             for k, v in row.items()})


def load_accepted_v5():
    root = ROOT / "data/runs/v5-preview-001"
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    metrics = json.loads((root / "metrics.json").read_text(encoding="utf-8"))
    receipt = json.loads((root / "import_receipt.json").read_text(encoding="utf-8"))
    if state.get("version") != 5 or state["run_id"] != "v5-preview-001":
        raise ValueError("Unexpected v5 checkpoint")
    if len(state["nodes"]) != metrics["nodes"] or len(state["edges"]) != metrics["edges"]:
        raise ValueError("V5 checkpoint differs from metrics")
    if receipt.get("status") != "private_preview_imported" or (receipt["nodes"], receipt["edges"]) != (metrics["nodes"], metrics["edges"]):
        raise ValueError("V5 import receipt is missing or mismatched")
    return state, metrics, receipt


def diagnostic():
    hosts = ["www.wikidata.org", "vi.wikipedia.org", "itunes.apple.com"]
    result = {}
    for host in hosts:
        try:
            socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            result[host] = "dns_ok"
        except socket.gaierror:
            result[host] = "dns_failure_before_http"
    return result


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v6-preview-001")
    parser.add_argument("--max-nodes", type=int, default=2200)
    parser.add_argument("--offline-audit", action="store_true", help="Role audit only; no source API or Neo4j")
    parser.add_argument("--import-neo4j", action="store_true")
    parser.add_argument("--max-wiki-requests", type=int, default=180)
    parser.add_argument("--max-itunes-requests", type=int, default=40)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", args.run_id):
        parser.exit(2, "Invalid run ID\n")
    if args.offline_audit and args.import_neo4j:
        parser.exit(2, "Offline audit cannot import\n")
    load_dotenv(ROOT / ".env", override=False)
    out = ROOT / "data/runs" / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    state, v5_metrics, v5_receipt = load_accepted_v5()
    priors = load_role_priors(ROOT / "config/role_priors_v6.csv")
    graph = V6Preview(state, priors, run_id=args.run_id, max_nodes=args.max_nodes)
    policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
    status = "offline_role_audit_only" if args.offline_audit else "competition_enrichment_completed"
    source_stats = {"wikidata_queries": 0, "wikidata_cache_hits": 0, "wikipedia_queries": 0,
                    "wiki_http_attempts": 0, "itunes_http_attempts": 0}
    wiki = None
    itunes = None
    if not args.offline_audit:
        try:
            policy.require("wikidata", "kg_storage")
            policy.require("wikipedia", "kg_storage")
            from vietmusicgraph.itunes import RateLimiter
            wiki_limiter = RateLimiter(ROOT / "data/discovery/wiki-rate.state", requests_per_minute=6)
            wiki_http = HTTPClient(timeout=12, retries=2, max_wait=300,
                                   request_budget=args.max_wiki_requests,
                                   before_request=wiki_limiter.acquire)
            wiki = WikipediaWikidataAdapter(http=wiki_http,
                                             cache_dir=ROOT / "data/discovery/wiki_v6",
                                             max_requests=args.max_wiki_requests)
            itunes = ITunesAdapter(cache_dir=ROOT / "data/discovery/itunes",
                                    checkpoint=out / "itunes_checkpoint.json", policy=policy,
                                    request_budget=args.max_itunes_requests, ttl=3600)
            seasons, facts = CompetitionEnrichmentAdapter(wiki).fetch()
            graph.add_seasons(seasons)
            graph.add_facts(facts, wiki, itunes)
            source_stats = {"wikidata_queries": wiki.wikidata_requests,
                            "wikidata_cache_hits": wiki.wikidata_cache_hits,
                            "wikipedia_queries": wiki.wikipedia_requests,
                            "wiki_http_attempts": wiki_http.stats["requests"],
                            "itunes_http_attempts": itunes.http.stats["requests"]}
            if not seasons or not facts:
                status = "insufficient_competition_evidence"
        except APIError as exc:
            status = "source_" + exc.category
            if wiki:
                source_stats.update({"wikidata_queries": wiki.wikidata_requests,
                                     "wikidata_cache_hits": wiki.wikidata_cache_hits,
                                     "wikipedia_queries": wiki.wikipedia_requests,
                                     "wiki_http_attempts": wiki.http.stats["requests"]})
            if itunes:
                source_stats["itunes_http_attempts"] = itunes.http.stats["requests"]
            graph.source_failures.append({"category": exc.category, "http_status": exc.status,
                                          "source_host": exc.host,
                                          "retry_after_seconds": exc.retry_after_seconds,
                                          "diagnostic": diagnostic()})
        except Exception as exc:
            status = "source_" + type(exc).__name__
            if wiki:
                source_stats.update({"wikidata_queries": wiki.wikidata_requests,
                                     "wikidata_cache_hits": wiki.wikidata_cache_hits,
                                     "wikipedia_queries": wiki.wikipedia_requests,
                                     "wiki_http_attempts": wiki.http.stats["requests"]})
            if itunes:
                source_stats["itunes_http_attempts"] = itunes.http.stats["requests"]
            graph.source_failures.append({"category": type(exc).__name__,
                                          "diagnostic": diagnostic()})
    metrics = graph.metrics(status)
    metrics["source_stats"] = source_stats
    metrics["v5_nodes"] = v5_metrics["nodes"]
    metrics["v5_edges"] = v5_metrics["edges"]
    metrics["v5_neo4j_run_id"] = v5_receipt["run_id"]
    atomic_json(out / "metrics.json", metrics)
    write_csv(out / "catalog_associations.csv", graph.catalog_associations)
    write_csv(out / "review_queue.csv", graph.review_queue)
    write_csv(out / "discovery_paths.csv", graph.discovery_paths)
    write_csv(out / "competition_bfs_queue.csv", graph.bfs_queue)
    # Keep the private preview snapshot separate from v5 and from official KG CSVs.
    atomic_json(out / "preview.json", graph.preview())
    if args.import_neo4j and status == "competition_enrichment_completed" and graph.competitions and any(
            e["relation"] in {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN", "COACHED_BY"} for e in graph.edges.values()):
        user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
            parser.exit(2, "V6 export ready, but Neo4j configuration is missing\n")
        try:
            from neo4j import GraphDatabase
            with GraphDatabase.driver(os.environ["NEO4J_URI"],
                                      auth=(user, os.environ["NEO4J_PASSWORD"]),
                                      connection_timeout=8) as driver:
                driver.verify_connectivity()
                receipt = import_private_preview(driver, graph.preview(),
                                                 database=os.getenv("NEO4J_DATABASE") or "neo4j")
                atomic_json(out / "import_receipt.json", receipt)
                metrics["neo4j"] = receipt
                atomic_json(out / "metrics.json", metrics)
        except Exception as exc:
            parser.exit(2, f"V6 export ready but Neo4j import failed: {type(exc).__name__}; no import claimed.\n")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0 if status in {"offline_role_audit_only", "competition_enrichment_completed"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
