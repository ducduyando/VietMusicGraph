#!/usr/bin/env python3
"""Pilot recording-specific role discovery from immutable v6.1-R data."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.competition_queue_v62 import competition_discovery_queue, competition_catalog_proposals
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.itunes import ITunesAdapter, RateLimiter
from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.wikimedia_role_v62 import WikidataRoleResolver, select_pilot
from vietmusicgraph.usage import UsagePolicy
from vietmusicgraph.wiki_adapter import WikipediaWikidataAdapter

BASE = ROOT / "data/runs/v6.1-role-recovery-001"
STATE = ROOT / "data/runs/v5-preview-001/state.json"
BASE_FILES = ("preview.json", "metrics.json", "unresolved_credits.csv", "checkpoint.json",
              "bfs_queue.csv", "discovery_paths.csv", "import_receipt.json")


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows, columns=None):
    rows = list(rows)
    columns = columns or sorted({k for row in rows for k in row}) or ["status"]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                             for k, v in row.items()})


def hash_files():
    return {name: hashlib.sha256((BASE / name).read_bytes()).hexdigest() for name in BASE_FILES}


def diagnose(host):
    try:
        address = socket.getaddrinfo(host, 443)[0][4][0]
        return {"host": host, "status": "dns_ok", "address": address}
    except OSError as exc:
        return {"host": host, "status": "dns_error", "error_type": type(exc).__name__}


def report_text(metrics):
    roles = metrics["new_role_edges_by_type"]
    lines = ["# VietMusicGraph v6.2 role pilot", "",
             f"Baseline: `{metrics['baseline_run_id']}`; run: `{metrics['run_id']}`.", "",
             "## Kết quả thực tế", "",
             f"- Node IDs giữ nguyên: {metrics['baseline_nodes_preserved']}/2016.",
             f"- Semantic edges giữ nguyên: {metrics['baseline_semantic_edges_preserved']}/1014.",
             "- `VMGCatalogLink`: 0 trong preview v6.2.",
             f"- Associations chọn cho pilot: {metrics['pilot_associations_selected']}; "
             f"đã thử qua API: {metrics['associations_attempted']}.",
             f"- Local recording metadata: {metrics['local_recording_metadata_coverage']}/1437 associations; "
             f"Song có Wikidata QID: {metrics['song_wikidata_qids']}.",
             f"- Recording matches: {metrics['recording_matches']}; credit candidates: "
             f"{metrics['credit_candidates_found']}; rejected: {metrics['credits_rejected']}.",
             f"- Edges mới: PERFORMED {roles.get('PERFORMED', 0)}, PRODUCED "
             f"{roles.get('PRODUCED', 0)}, SONGWRITER_OF {roles.get('SONGWRITER_OF', 0)}, "
             f"FEATURED_ON {roles.get('FEATURED_ON', 0)}.",
             f"- Associations chưa giải quyết: {metrics['unresolved_associations']}.",
             f"- Orphan semantic nodes: {metrics['orphan_nodes_before']} trước / "
             f"{metrics['orphan_nodes_after']} sau.",
             f"- Competition Artists trong priority queue: {metrics['competition_artists_queued']} "
             f"({metrics['competition_artists_without_song_edge']} chưa có semantic Song edge); "
             f"đã crawl: {metrics['competition_artists_crawled']}.",
             f"- BFS checkpoint giữ nguyên: {metrics['bfs_checkpoint_preserved']}; "
             f"collaboration paths giữ nguyên: {metrics['collaboration_paths_preserved']}.",
             f"- Studio Song mới: {metrics['new_studio_songs_materialized']}; "
             f"Album mới: {metrics['new_albums_materialized']}.",
             f"- API calls thành công/thử: {metrics['api_calls']}. "
             f"Trạng thái: `{metrics['halt_reason']}`.",
             f"- Neo4j: `{metrics['neo4j_import']['status']}`.", "",
             "## Chẩn đoán nguồn", ""]
    for host, result in metrics["network_diagnostics"].items():
        lines.append(f"- `{host}`: `{result['status']}` (kiểm tra DNS độc lập).")
    lines += ["", "Pilot selection theo Artist:"]
    for name, count in metrics["pilot_selection_by_artist"].items():
        lines.append(f"- {name}: {count}")
    lines += ["", "Pilot này dùng Wikidata structured statements để tìm role evidence; "
              "Wikipedia giữ context trong pipeline hiện có và chưa được dùng để "
              "trích credit văn bản tự do. iTunes chỉ dùng cho recording ID và discovery. "
              "Một Wikidata item chỉ khớp recording khi "
              "P10110 chứa đúng iTunes track ID. Artist phải khớp QID hoặc P2850 "
              "với đúng iTunes artist ID. Tên giống nhau không tạo edge. "
              "Không có dữ liệu giả hoặc fixture nào được tính là credit live.", "",
              "## Quyền và giới hạn", "",
              "Wikidata structured data dùng CC0 theo "
              "[trang dữ liệu Wikidata](https://www.wikidata.org/wiki/Help:Data_access); "
              "[P10110](https://www.wikidata.org/wiki/Property:P10110) là Apple Music/iTunes "
              "track ID và [P2850](https://www.wikidata.org/wiki/Property:P2850) là artist ID. "
              "Quyền lưu catalog iTunes vẫn pending; discovery proposals không được "
              "import làm KG. Không tuyên bố đã đạt mục tiêu role resolution khi "
              "chưa chạy được API và chưa có nguồn chứng minh từng vai trò. "
              "Competition Stage-as-Album và BFS mở rộng chưa chạy vì không có "
              "tiết mục/credit đã xác minh; không tạo stage hay studio Song giả.", "",
              "## Chạy tiếp khi mạng hoạt động", "",
              "Chạy lại đúng run ID để resume. Có thể đặt `WIKIPEDIA_USER_AGENT` "
              "trong `.env` với contact thật của dự án:", "",
              "```bash", ".venv/bin/python scripts/run_v62.py --run-id v6.2-wikidata-pilot-001 "
              "--pilot-count 40 --max-api-calls 100 --competition-crawl 3", "```", "",
              "Pilot chỉ được mở rộng khi `associations_attempted=40`, có recording matches "
              "đủ chắc chắn, và credit source_supported có quyền sử dụng. "
              "Nếu vẫn bằng 0 sau khi API chạy thành công, cần đánh giá lại nguồn/matching; "
              "không coi bản v6.2 là hoàn thành.", "",
              "**Quyết định hiện tại: HOLD.** Pipeline và kiểm thử đã sẵn sàng; "
              "pilot live, role resolution và Neo4j import chưa đạt nghiệm thu."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v6.2-wikidata-pilot-001")
    parser.add_argument("--pilot-count", type=int, default=40)
    parser.add_argument("--max-api-calls", type=int, default=100)
    parser.add_argument("--competition-crawl", type=int, default=3)
    parser.add_argument("--import-neo4j", action="store_true")
    args = parser.parse_args()
    if not 30 <= args.pilot_count <= 50:
        parser.error("Pilot size must be 30–50 associations")
    load_dotenv(ROOT / ".env", override=False)
    out = ROOT / "data/runs" / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    before = hash_files()
    baseline = json.loads((BASE / "preview.json").read_text(encoding="utf-8"))
    baseline_metrics = json.loads((BASE / "metrics.json").read_text(encoding="utf-8"))
    associations = read_csv(BASE / "unresolved_credits.csv")
    state = json.loads(STATE.read_text(encoding="utf-8"))
    assert (len(baseline["nodes"]), len(baseline["edges"]), len(associations)) == (2016, 1014, 1437)
    assert baseline_metrics["nodes"] == 2016 and baseline_metrics["semantic_edges"] == 1014
    assert all(a["track_id"] in state["record_index"] for a in associations)
    selected = select_pilot(associations, baseline["nodes"], limit=args.pilot_count)
    queue = competition_discovery_queue(baseline["nodes"], baseline["edges"])
    write_csv(out / "pilot_selection.csv", selected)
    write_csv(out / "competition_discovery_queue.csv", queue)
    network = {host: diagnose(host) for host in
               ("www.wikidata.org", "vi.wikipedia.org", "itunes.apple.com")}
    policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
    prior = json.loads((out / "checkpoint.json").read_text(encoding="utf-8")) if (out / "checkpoint.json").exists() else {}
    if prior and prior.get("source_system") != "wikidata":
        parser.error("This run ID belongs to another source pipeline; choose a new run ID")
    completed = set(prior.get("completed_pairs", []))
    new_edges = prior.get("new_edges", [])
    review = prior.get("review", [])
    failure_counts = Counter(prior.get("failure_counts", {}))
    source_failures = list(prior.get("source_failures", []))
    for host, result in network.items():
        if result["status"] != "dns_ok" and not any(x.get("host") == host for x in source_failures):
            source_failures.append({"host": host, "category": result["status"],
                                    "http_status": None})
    resolver_stats = Counter(prior.get("resolver_stats", {}))
    previous_api_calls = prior.get("api_calls", 0)
    api_calls = previous_api_calls
    halted = "pilot_completed"
    if network["www.wikidata.org"]["status"] != "dns_ok":
        halted = "wikidata_dns_error_before_http"
    elif prior.get("retry_not_before", 0) > time.time():
        halted = "wikidata_retry_after_pending"
    elif not policy.permitted("wikidata", "kg_storage"):
        halted = "wikidata_storage_rights_not_confirmed"
    else:
        wiki_limiter = RateLimiter(ROOT / "data/discovery/wikidata-rate.state",
                                   requests_per_minute=15)
        http = HTTPClient(timeout=12, retries=2, max_wait=60,
                          request_budget=args.max_api_calls,
                          before_request=wiki_limiter.acquire)
        adapter = WikipediaWikidataAdapter(
            cache_dir=ROOT / "data/discovery/wiki_v6",
            user_agent=os.getenv("WIKIPEDIA_USER_AGENT") or "VietMusicGraph/0.2 (research pilot)",
            http=http, max_requests=args.max_api_calls)
        resolver = WikidataRoleResolver(baseline["nodes"], baseline["edges"] + new_edges,
                                       associations, state["record_index"], adapter)
        for row in selected:
            key = row["artist_id"] + "|" + row["track_id"]
            if key in completed:
                continue
            try:
                resolver.process(row)
            except APIError as exc:
                halted = "wikidata_" + exc.category
                source_failures.append({"source": "wikidata", "category": exc.category,
                                        "http_status": exc.status, "pair": key,
                                        "retry_after_seconds": exc.retry_after_seconds})
                api_calls = previous_api_calls + adapter.http.stats["requests"]
                retry_not_before = (time.time() + exc.retry_after_seconds
                                    if exc.retry_after_seconds is not None else 0)
                atomic_json(out / "checkpoint.json", {"source_system": "wikidata",
                            "completed_pairs": sorted(completed),
                            "new_edges": new_edges, "review": review,
                            "failure_counts": dict(failure_counts), "source_failures": source_failures,
                            "resolver_stats": dict(resolver_stats), "api_calls": api_calls,
                            "retry_not_before": retry_not_before})
                break
            completed.add(key)
            new_edges.extend(resolver.new_edges)
            resolver.new_edges.clear()
            review.extend(resolver.review)
            resolver.review.clear()
            failure_counts.update(resolver.failures)
            resolver.failures.clear()
            resolver_stats.update(resolver.stats)
            resolver.stats.clear()
            api_calls = previous_api_calls + adapter.http.stats["requests"]
            atomic_json(out / "checkpoint.json", {"source_system": "wikidata",
                        "completed_pairs": sorted(completed),
                        "new_edges": new_edges, "review": review,
                        "failure_counts": dict(failure_counts), "source_failures": source_failures,
                        "resolver_stats": dict(resolver_stats), "api_calls": api_calls})
        api_calls = previous_api_calls + adapter.http.stats["requests"]

    proposals = []
    competition_status = "not_started_role_pilot_incomplete"
    if halted == "pilot_completed" and len(completed) == len(selected) and args.competition_crawl:
        if network["itunes.apple.com"]["status"] != "dns_ok":
            competition_status = "itunes_dns_error_before_http"
        else:
            adapter = ITunesAdapter(cache_dir=ROOT / "data/discovery/itunes", policy=policy,
                                    request_budget=min(20, args.max_api_calls))
            try:
                proposals = competition_catalog_proposals(queue, adapter,
                                                           max_artists=args.competition_crawl)
                competition_status = "catalog_candidates_only"
            except APIError as exc:
                competition_status = "itunes_" + exc.category
                source_failures.append({"source": "itunes", "category": exc.category,
                                        "http_status": exc.status})
            api_calls += adapter.http.stats["requests"]
    atomic_json(out / "competition_catalog_proposals.json", proposals)
    # The BFS scheduler/checkpoint is copied, never rewritten by this role pilot.
    for name in ("bfs_queue.csv", "discovery_paths.csv"):
        target = out / name
        if not target.exists():
            target.write_bytes((BASE / name).read_bytes())
    bfs_checkpoint = out / "bfs_checkpoint.json"
    if not bfs_checkpoint.exists():
        bfs_checkpoint.write_bytes((BASE / "checkpoint.json").read_bytes())
    preview = {"run_id": args.run_id, "scope": "v62_role_resolution",
               "mode": "semantic_role_preview", "nodes": baseline["nodes"],
               "edges": baseline["edges"] + new_edges,
               "metrics": {"edges_by_relation": dict(Counter(e["relation"] for e in baseline["edges"] + new_edges))}}
    if (out / "import_receipt.json").exists() and (out / "preview.json").exists() and json.loads(
            (out / "preview.json").read_text(encoding="utf-8")) != preview:
        parser.error("Imported run is immutable; use a new run ID")
    atomic_json(out / "preview.json", preview)
    write_csv(out / "role_evidence_review.csv", review)
    write_csv(out / "new_role_edges.csv", new_edges)
    resolved_pairs = {(e["source"], e["target"]) for e in new_edges}
    write_csv(out / "unresolved_credits.csv", [a for a in associations
                                               if (a["artist_id"], a["track_id"]) not in resolved_pairs])
    touched_before = {v for e in baseline["edges"] for v in (e["source"], e["target"])}
    touched_after = {v for e in preview["edges"] for v in (e["source"], e["target"])}
    metrics = {"run_id": args.run_id, "baseline_run_id": "v6.1-role-recovery-001",
               "baseline_sha256": before, "baseline_nodes_preserved": len(baseline["nodes"]),
               "baseline_semantic_edges_preserved": len(baseline["edges"]),
               "nodes": len(preview["nodes"]), "semantic_edges": len(preview["edges"]),
               "nodes_by_type": dict(Counter(n["type"] for n in preview["nodes"])),
               "edges_by_relation": dict(Counter(e["relation"] for e in preview["edges"])),
               "unresolved_associations_baseline": len(associations),
               "local_recording_metadata_coverage": sum(a["track_id"] in state["record_index"]
                                                       for a in associations),
               "song_wikidata_qids": sum(n["type"] == "Song" and bool(n.get("wikidata_qid"))
                                           for n in baseline["nodes"]),
               "pilot_associations_selected": len(selected), "associations_attempted": len(completed),
               "pilot_selection_by_artist": dict(Counter(r["artist_name"] for r in selected)),
               "recording_matches": resolver_stats["recording_matches"],
               "credit_candidates_found": resolver_stats["credit_candidates_found"],
               "credits_rejected": resolver_stats["credits_rejected"],
               "new_role_edges_by_type": dict(Counter(e["relation"] for e in new_edges)),
               "unresolved_associations": len(associations) - len(resolved_pairs),
               "orphan_nodes_before": len(baseline["nodes"]) - len(touched_before),
               "orphan_nodes_after": len(preview["nodes"]) - len(touched_after),
               "competition_artists_queued": len(queue),
               "competition_artists_without_song_edge": sum(not q["has_semantic_song_edge"] for q in queue),
               "competition_artists_crawled": len(proposals),
               "competition_catalog_status": competition_status,
               "competition_artists_matched_existing_ids": len(queue),
               "collaboration_paths_preserved": len(read_csv(BASE / "discovery_paths.csv")),
               "bfs_checkpoint_preserved": hashlib.sha256(bfs_checkpoint.read_bytes()).hexdigest()
               == before["checkpoint.json"],
               "new_studio_songs_materialized": 0, "new_albums_materialized": 0,
               "api_calls": api_calls, "source_failures": source_failures,
               "failure_counts": dict(failure_counts), "network_diagnostics": network,
               "halt_reason": halted, "rights_status": {
                   "wikidata_structured_statements": "CC0_per_official_data_access_terms",
                   "itunes_catalog": "pending_no_new_catalog_nodes_imported"},
               "neo4j_import": {"status": "not_requested"}}
    if args.import_neo4j and halted == "pilot_completed" and len(completed) == len(selected) and new_edges:
        from neo4j import GraphDatabase
        user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
            metrics["neo4j_import"] = {"status": "not_imported", "reason": "credentials_missing"}
        else:
            try:
                with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                                          connection_timeout=8) as driver:
                    driver.verify_connectivity()
                    receipt = import_private_preview(driver, preview,
                                                     database=os.getenv("NEO4J_DATABASE") or "neo4j")
                atomic_json(out / "import_receipt.json", receipt)
                metrics["neo4j_import"] = receipt
            except Exception as exc:
                metrics["neo4j_import"] = {"status": "not_imported", "reason": type(exc).__name__}
    elif args.import_neo4j:
        metrics["neo4j_import"] = {"status": "not_imported",
                                   "reason": "pilot_incomplete" if halted != "pilot_completed" else "no_new_role_evidence"}
    if hash_files() != before:
        raise RuntimeError("v6.1-R baseline changed during v6.2 pilot")
    atomic_json(out / "metrics.json", metrics)
    (out / "smoke_report.md").write_text(report_text(metrics), encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("run_id", "pilot_associations_selected", "associations_attempted",
                                            "recording_matches", "new_role_edges_by_type", "halt_reason",
                                            "api_calls", "neo4j_import")}, ensure_ascii=False, indent=2))
    return 0 if halted == "pilot_completed" and new_edges else 2


if __name__ == "__main__":
    raise SystemExit(main())
