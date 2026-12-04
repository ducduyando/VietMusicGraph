#!/usr/bin/env python3
"""Continue V1.4: source-backed competition seasons and locked priority Artists."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.competition_v14 import extract_program_candidates
from vietmusicgraph.competition_v14_graph import add_program_candidates
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.itunes import ITunesAdapter, RateLimiter
from vietmusicgraph.normalize import match_key, accentless_candidate_key
from vietmusicgraph.rebuild_v1 import CandidateRegistry, DualSeedBFS, RebuildGraph
from vietmusicgraph.usage import UsagePolicy
from vietmusicgraph.wikipedia import WikipediaClient, parse_page
from scripts.run_rebuild_v1 import read_csv, write_csv

BASE = "vmg-v1.4-live-001"


class PriorityStorefrontAdapter:
    """Use US only if a user-locked profile has no VN catalog results."""
    def __init__(self, delegate, locked_ids):
        self.delegate = delegate
        self.locked_ids = set(locked_ids)
        self.fallbacks = Counter()

    @staticmethod
    def _has_records(rows, wrapper):
        return any(row.get("wrapperType") == wrapper for row in rows)

    def lookup_artist_songs(self, aid, limit=200):
        rows = self.delegate.lookup_artist_songs(aid, limit=limit, country="VN")
        if str(aid) in self.locked_ids and not self._has_records(rows, "track"):
            self.fallbacks["artist_songs_us"] += 1
            return self.delegate.lookup_artist_songs(aid, limit=limit, country="US")
        return rows

    def lookup_artist_albums(self, aid, limit=200):
        rows = self.delegate.lookup_artist_albums(aid, limit=limit, country="VN")
        if str(aid) in self.locked_ids and not self._has_records(rows, "collection"):
            self.fallbacks["artist_albums_us"] += 1
            return self.delegate.lookup_artist_albums(aid, limit=limit, country="US")
        return rows

    def lookup_album(self, cid, limit=200):
        rows = self.delegate.lookup_album(cid, limit=limit, country="VN")
        if not self._has_records(rows, "track"):
            self.fallbacks["album_tracklist_us"] += 1
            return self.delegate.lookup_album(cid, limit=limit, country="US")
        return rows


def dns(host):
    try:
        socket.getaddrinfo(host, 443)
        return "dns_ok"
    except OSError as exc:
        return "dns_error:" + type(exc).__name__


def graph_from_preview(path, run_id):
    preview = json.loads(path.read_text(encoding="utf-8"))
    graph = RebuildGraph(run_id)
    graph.nodes = {n["id"]: {**n, "run_id": run_id} for n in preview["nodes"]}
    graph.edges = {(e["source"], e["relation"], e["target"], e.get("stage_scope") or e.get("competition_id") or ""):
                   {**e, "run_id": run_id} for e in preview["edges"]}
    if len(graph.nodes) != len(preview["nodes"]) or len(graph.edges) != len(preview["edges"]):
        raise ValueError("Baseline contains duplicate IDs or edge keys")
    return preview, graph


def cached_page(title, lang):
    for directory in (ROOT / "data/discovery/wiki_v14" / lang, ROOT / "data/discovery/wiki_v6"):
        if not directory.exists():
            continue
        for path in directory.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("params", {}).get("action") == "parse" and data["params"].get("page") == title:
                    page = parse_page(data["response"])
                    if lang == "en":
                        page.source_url = page.source_url.replace("vi.wikipedia.org", "en.wikipedia.org")
                    return page
            except (ValueError, KeyError, APIError):
                continue
    return None


def fetch_page(seed, *, allow_live, clients):
    title, lang = seed["page_title"], seed["wikipedia_language"]
    page = cached_page(title, lang)
    if page:
        return page, "cached_mediawiki_revision"
    host = lang + ".wikipedia.org"
    if not allow_live:
        return None, "cache_missing_live_not_requested"
    if dns(host) != "dns_ok":
        return None, "blocked_dns_before_http"
    try:
        return clients[lang].page(title), "live_mediawiki_api"
    except APIError as exc:
        return None, "mediawiki_" + exc.category


def page_matches_season(page, seed):
    # All five new sources must be season-specific pages. Redirects to a
    # general series article are discovery, not evidence for this season.
    title = accentless_candidate_key(page.title)
    number = re.escape(str(seed["season"]))
    return bool(re.search(r"(?:mua|season)\s*" + number + r"\b", title))


def _registry(seeds, graph):
    registry = CandidateRegistry(seeds)
    for n in graph.nodes.values():
        if n["type"] == "Artist" and n.get("itunes_artist_id") and n["itunes_artist_id"] not in registry.by_id:
            registry.add({"name": n["name"], "aliases": n.get("aliases", ""),
                          "itunes_artist_id": n["itunes_artist_id"],
                          "primary_role": n.get("primary_role", "performer"),
                          "identity_status": n.get("identity_status", "baseline_identity")})
    return registry


def run(args):
    load_dotenv(ROOT / ".env", override=False)
    if args.run_id == args.baseline_run_id:
        raise ValueError("Do not overwrite baseline")
    base_path = ROOT / "data/runs" / args.baseline_run_id / "preview.json"
    if not base_path.exists():
        raise FileNotFoundError(base_path)
    output = ROOT / "data/runs" / args.run_id
    if (output / "preview.json").exists() and not args.resume:
        raise ValueError("Run exists; use --resume or a new run ID")
    output.mkdir(parents=True, exist_ok=True)
    baseline, graph = graph_from_preview(base_path, args.run_id)
    baseline_node_ids, baseline_edge_keys = set(graph.nodes), set(graph.edges)
    seeds = read_csv(ROOT / "config/competition_seeds_v14.csv")
    artist_seeds = read_csv(ROOT / "config/artist_seeds.csv")
    registry = _registry(artist_seeds, graph)
    cache_root = ROOT / "data/discovery/wiki_v14"
    clients = {}
    for lang in ("vi", "en"):
        limiter = RateLimiter(ROOT / f"data/discovery/wiki-{lang}-rate.state", requests_per_minute=15)
        http = HTTPClient(timeout=15, retries=2, request_budget=args.wiki_budget,
                          before_request=limiter.acquire)
        clients[lang] = WikipediaClient(api_url=f"https://{lang}.wikipedia.org/w/api.php",
                                        cache_dir=cache_root / lang, http=http)
    checkpoint = output / "checkpoint.json"
    completed, source_audit, review, extracted_counts = set(), [], [], Counter()
    bfs_state = None
    if args.resume and checkpoint.exists():
        state = json.loads(checkpoint.read_text(encoding="utf-8"))
        completed = set(state["completed_seasons"])
        source_audit = state["source_audit"]
        review = state["review"]
        extracted_counts = Counter(state["extracted_counts"])
        bfs_state = state.get("bfs")
        graph.nodes = {n["id"]: n for n in state["nodes"]}
        graph.edges = {(e["source"], e["relation"], e["target"], e.get("stage_scope") or e.get("competition_id") or ""): e
                       for e in state["edges"]}

    def save(bfs=None):
        atomic_json(checkpoint, {"completed_seasons": sorted(completed), "source_audit": source_audit,
                                 "review": review, "extracted_counts": dict(extracted_counts),
                                 "bfs": bfs.state if bfs else bfs_state,
                                 "nodes": list(graph.nodes.values()), "edges": list(graph.edges.values())})

    for seed in seeds:
        baseline_cast_refresh = seed["series_name"] == "Anh Trai Say Hi" and seed["season"] == "1"
        if seed["source_status"] == "baseline_materialized" and not baseline_cast_refresh:
            continue
        key = seed["series_name"] + ":" + seed["season"]
        if key in completed:
            continue
        page, fetch_status = fetch_page(seed, allow_live=args.source == "live", clients=clients)
        row = {"series_name": seed["series_name"], "season": seed["season"],
               "page_title": seed["page_title"], "source_url": seed["source_url"],
               "fetch_status": fetch_status, "pageid": page.pageid if page else "",
               "revid": page.revid if page else "", "cast_candidates": 0,
               "performance_candidates": 0, "materialization_status": "not_attempted",
               "contestant_edges_attempted": 0, "performer_edges_attempted": 0}
        if page and not page_matches_season(page, seed):
            row["materialization_status"] = "page_redirected_to_nonseason_article"
            page = None
        if page:
            parsed = extract_program_candidates(page, series_name=seed["series_name"], season=int(seed["season"]))
            if baseline_cast_refresh:
                # V1.3 already has stage IDs and lineups. Reconcile its cast
                # table without creating another set of S1 stage Albums.
                parsed["performances"] = []
            row["cast_candidates"] = len(parsed["cast"])
            row["performance_candidates"] = len(parsed["performances"])
            stats, unresolved, status = add_program_candidates(graph, registry, seed, parsed)
            row["materialization_status"] = status
            row["contestant_edges_attempted"] = stats.get("contestant_edges", 0)
            row["performer_edges_attempted"] = stats.get("performer_edges", 0)
            extracted_counts.update(stats)
            review.extend(unresolved)
            review.extend({"reason": r["reason"], "source_url": page.source_url,
                           "series_name": seed["series_name"], "season": seed["season"],
                           "table": r.get("table", ""), "row": r.get("row", "")}
                          for r in parsed["rejected"])
        source_audit = [old for old in source_audit if
                        old["series_name"] + ":" + old["season"] != key]
        source_audit.append(row)
        # A DNS/cache miss is a pending source, never a completed season.
        if page:
            completed.add(key)
        save()

    # The new user-locked Artist IDs are crawled by the existing Artist-first
    # scheduler. Competition Artists with locked IDs join the same frontier.
    bfs = DualSeedBFS(graph, registry, state=bfs_state, max_depth=2, max_songs_per_turn=20)
    if bfs_state is None:
        for aid in ("1537153447", "151975111"):
            bfs.enqueue(aid, source="seed")
        for edge in list(graph.edges.values()):
            if edge["relation"] in {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN"} and edge["source"].startswith("itunes:artist:"):
                if edge["source"] not in baseline_node_ids:
                    bfs.enqueue(edge["source"].split(":")[-1], source="competition",
                                path=[edge["target"], edge["source"]])
    itunes_http = None
    if args.source == "live" and dns("itunes.apple.com") == "dns_ok":
        policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
        limiter = RateLimiter(ROOT / "data/discovery/itunes-rate.state", requests_per_minute=15)
        itunes_http = HTTPClient(timeout=10, retries=2, request_budget=args.itunes_budget,
                                 before_request=limiter.acquire)
        delegate = ITunesAdapter(http=itunes_http, limiter=limiter, policy=policy,
                                 cache_dir=ROOT / "data/discovery/itunes",
                                 checkpoint=output / "itunes_checkpoint.json", limit=200)
        adapter = PriorityStorefrontAdapter(delegate, {"1537153447", "151975111"})
        steps = 0
        while bfs.state["frontier"] and steps < args.max_steps:
            state_before = json.loads(json.dumps(bfs.state, ensure_ascii=False))
            nodes_before, edges_before = set(graph.nodes), set(graph.edges)
            try:
                bfs.step(adapter)
            except APIError as exc:
                # step pops the Artist before the HTTP request; keep the exact
                # stage/frontier on a budget, 429, or transient network error.
                bfs.state = state_before
                for nid in graph.nodes.keys() - nodes_before:
                    del graph.nodes[nid]
                for key in graph.edges.keys() - edges_before:
                    del graph.edges[key]
                review.append({"reason": "itunes_" + exc.category, "stage": "artist_bfs"})
                save(bfs)
                break
            steps += 1
            save(bfs)
    else:
        steps = 0
        save(bfs)
    graph.validate()
    if not baseline_node_ids <= graph.nodes.keys() or not baseline_edge_keys <= graph.edges.keys():
        raise ValueError("Baseline preservation failure")
    metrics = graph.metrics()
    metrics.update({"run_id": args.run_id, "baseline_run_id": args.baseline_run_id,
                    "baseline_nodes_preserved": len(baseline_node_ids),
                    "baseline_edges_preserved": len(baseline_edge_keys),
                    "new_nodes_by_type": dict(Counter(n["type"] for n in graph.nodes.values() if n["id"] not in baseline_node_ids)),
                    "new_edges_by_relation": dict(Counter(k[1] for k in graph.edges.keys() - baseline_edge_keys)),
                    "competition_seasons_attempted": len(source_audit),
                    "competition_seasons_materialized": sum(n["type"] == "Competition" for n in graph.nodes.values()),
                    "competition_source_status": dict(Counter(r["fetch_status"] for r in source_audit)),
                    "locked_artist_ids": {"Low G": "1537153447", "Shiki": "151975111"},
                    "artist_bfs_crawled_this_run": len(bfs.state["visited_artist_ids"]),
                    "artist_bfs_queue_remaining": len(bfs.state["frontier"]),
                    "itunes_http": dict(itunes_http.stats) if itunes_http else {"successful_http": 0},
                    "itunes_storefront_fallbacks": dict(adapter.fallbacks) if itunes_http else {},
                    "source_mode": args.source,
                    "network": {h: dns(h) for h in ("itunes.apple.com", "vi.wikipedia.org", "en.wikipedia.org")},
                    "storage_rights": "Wikipedia CC-BY-SA attribution required; iTunes metadata private preview pending rights review",
                    "neo4j_import_status": "not_requested"})
    preview = {"run_id": args.run_id, "scope": "fresh_rebuild_v1_private",
               "baseline_run_id": args.baseline_run_id,
               "nodes": list(graph.nodes.values()), "edges": list(graph.edges.values()), "metrics": metrics}
    atomic_json(output / "preview.json", preview)
    atomic_json(output / "metrics.json", metrics)
    write_csv(output / "nodes.csv", preview["nodes"], sorted({k for n in preview["nodes"] for k in n}))
    write_csv(output / "edges.csv", preview["edges"], sorted({k for e in preview["edges"] for k in e}))
    write_csv(output / "competition_source_audit.csv", source_audit,
              ["series_name", "season", "page_title", "source_url", "fetch_status", "pageid", "revid",
               "cast_candidates", "performance_candidates", "materialization_status",
               "contestant_edges_attempted", "performer_edges_attempted"])
    write_csv(output / "competition_review_queue.csv", review,
              ["name", "wiki_title", "reason", "source_url", "source_record", "series_name", "season", "table", "row", "stage"])
    write_csv(output / "artist_bfs_frontier.csv", bfs.state["frontier"], ["artist_id", "depth", "stage", "source", "path"])
    atomic_json(output / "import_receipt.json", {"status": "not_imported", "run_id": args.run_id,
                                                 "reason": "explicit_import_not_requested"})
    report = [f"# V1.4 Competition continuation — {args.run_id}", "",
              f"Baseline {args.baseline_run_id}: {len(baseline_node_ids)} nodes / {len(baseline_edge_keys)} edges preserved.",
              f"Preview: {metrics['nodes']} nodes / {metrics['edges']} edges.",
              f"New nodes by type: {metrics['new_nodes_by_type']}; new edges by relation: {metrics['new_edges_by_relation']}.",
              f"Orphan nodes: {metrics['orphan_nodes']}.",
              f"Source mode: {args.source}; iTunes HTTP: {metrics['itunes_http']}.",
              "", "## Five requested season sources", ""]
    report += [f"- {r['series_name']} S{r['season']}: {r['fetch_status']}; "
               f"cast candidates={r['cast_candidates']}, performance candidates={r['performance_candidates']}, "
               f"materialization={r['materialization_status']}." for r in source_audit]
    report += ["", "## Identity and semantics", "",
               "- Low G 1537153447 and Shiki 151975111 were locked from user-provided Apple Music profile URLs.",
               "- Fixed-role iTunes edges remain inferred_candidate, never human_verified.",
               "- Wikipedia table edges remain source_supported_candidate, not human_verified.",
               "- Names without resolvable identity remain in competition_review_queue.csv.",
               "- No Event or catalog relationship was introduced; studio and competition_live Songs retain separate IDs.",
               "- A source blocked before HTTP remains pending in the checkpoint and is retried by --resume.",
               "- King of Rap bracket cells yield identity candidates; only locked Artist names can become contestant edges.",
               "- Wikipedia links to a band page cannot identify an individual Artist.",
               "- Oversized or irregular HTML tables are reviewed rather than aborting the entire season crawl.",
               "- Neo4j import was not requested in this run; use explicit importer after reviewing rights and preview.",
               "", "## Resume on a networked Terminal", "",
               f"`.venv/bin/python scripts/run_v14_competitions.py --run-id {args.run_id} --source live --resume --wiki-budget 10 --itunes-budget 40 --max-steps 40`",
               ""]
    (output / "smoke_report.md").write_text("\n".join(report), encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("nodes", "edges", "new_nodes_by_type", "new_edges_by_relation",
                                                "competition_source_status", "artist_bfs_queue_remaining", "itunes_http")}, ensure_ascii=False))
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default="vmg-v1.4-competition-001")
    parser.add_argument("--baseline-run-id", default=BASE)
    parser.add_argument("--source", choices=("cache", "live"), default="cache")
    parser.add_argument("--wiki-budget", type=int, default=10)
    parser.add_argument("--itunes-budget", type=int, default=40)
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--resume", action="store_true")
    run(parser.parse_args())
