#!/usr/bin/env python3
"""Conservative V1.4 extension: preserve V1.3 and crawl locked priority IDs.

Replay mode consumes retained source records. It never claims a live crawl.
Unresolved names and competition seasons remain review items, not graph facts.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.rebuild_v1 import RebuildGraph, DualSeedBFS
from vietmusicgraph.normalize import match_key
from vietmusicgraph.itunes import ITunesAdapter, RateLimiter
from vietmusicgraph.http import HTTPClient, APIError
from vietmusicgraph.usage import UsagePolicy
from dotenv import load_dotenv
from scripts.run_rebuild_v1 import SourceCheckpointReplay, make_registry, read_csv, write_csv

BASE = "vmg-graph-fix-v1.3-001"
RUN = "vmg-v1.4-001"


def dns(host):
    try:
        socket.getaddrinfo(host, 443)
        return "dns_ok"
    except OSError as exc:
        return "dns_error:" + type(exc).__name__


def load_graph(run_id):
    baseline = json.loads((ROOT / "data/runs" / BASE / "preview.json").read_text(encoding="utf-8"))
    graph = RebuildGraph(run_id)
    graph.nodes = {n["id"]: {**n, "run_id": run_id} for n in baseline["nodes"]}
    graph.edges = {}
    for e in baseline["edges"]:
        row = {**e, "run_id": run_id}
        key = (row["source"], row["relation"], row["target"], row.get("stage_scope") or row.get("competition_id") or "")
        if key in graph.edges:
            raise ValueError("Duplicate baseline relationship")
        graph.edges[key] = row
    return baseline, graph


def artist_coverage(graph, bfs, priorities):
    song_links = defaultdict(set)
    albums = defaultdict(set)
    live = defaultdict(set)
    for e in graph.edges.values():
        if e["relation"] in {"PERFORMED", "PRODUCED", "FEATURED_ON", "SONGWRITER_OF"}:
            song_links[e["source"]].add(e["target"])
            if graph.nodes[e["target"]].get("version") == "competition_live":
                live[e["source"]].add(e["target"])
        if e["relation"] == "RELEASED":
            albums[e["source"]].add(e["target"])
    priority_names = {match_key(r["name"]): r for r in priorities}
    rows = []
    for n in graph.nodes.values():
        if n["type"] != "Artist":
            continue
        aid = str(n.get("itunes_artist_id") or "")
        coverage = bfs.state["coverage"].get(aid, {})
        rows.append({"artist_id": n["id"], "name": n["name"], "identity_status": n.get("identity_status", ""),
                     "artist_discovered": True, "artist_materialized": True,
                     "artist_crawled": aid in bfs.state["visited_artist_ids"],
                     "song_lookup_count": coverage.get("song_lookup_returned", ""),
                     "unique_studio_song_count": len(song_links[n["id"]] - live[n["id"]]),
                     "album_count": len(albums[n["id"]]), "live_song_count": len(live[n["id"]]),
                     "role_song_count": len(song_links[n["id"]]), "catalog_empty": coverage.get("crawl_status") == "catalog_empty",
                     "potentially_truncated": coverage.get("lookup_limit_hit", ""),
                     "crawl_depth": n.get("bfs_depth", ""), "discovery_source": n.get("seed_source", ""),
                     "crawl_status": coverage.get("crawl_status", "baseline_status_unknown"),
                     "priority_v14": bool(priority_names.get(match_key(n["name"])))})
    return rows


def run(args):
    load_dotenv(ROOT / ".env", override=False)
    if args.run_id == BASE:
        raise ValueError("V1.3 baseline cannot be overwritten")
    out = ROOT / "data/runs" / args.run_id
    if out.exists() and (out / "preview.json").exists() and not args.resume:
        raise ValueError("Run already exists; use --resume or new run ID")
    out.mkdir(parents=True, exist_ok=True)
    baseline, graph = load_graph(args.run_id)
    baseline_nodes = set(graph.nodes)
    baseline_edges = set(graph.edges)
    priorities = read_csv(ROOT / "config/priority_artists_v14.csv")
    seasons = read_csv(ROOT / "config/competition_seeds_v14.csv")
    if len(seasons) != 10:
        raise ValueError("V1.4 registry must contain ten season candidates")
    seeds = read_csv(ROOT / "config/artist_seeds.csv")
    registry, source = make_registry(seeds)
    for p in priorities:
        aid = str(p.get("locked_itunes_artist_id") or "").strip()
        if aid and aid not in registry.by_id:
            registry.add({"name": p["name"], "aliases": p.get("aliases", ""),
                          "itunes_artist_id": aid, "primary_role": "performer",
                          "identity_status": "identity_locked", "seed_id": "priority_v14"})
    # Historical title candidates are useful review data but are not locked
    # identities. Only seeds or V1.3 Artist IDs can be used automatically.
    allowed_ids = {s["itunes_artist_id"] for s in seeds if s["itunes_artist_id"]}
    allowed_ids.update(str(n.get("itunes_artist_id")) for n in graph.nodes.values()
                       if n["type"] == "Artist" and n.get("itunes_artist_id"))
    registry.by_id = {aid: row for aid, row in registry.by_id.items() if aid in allowed_ids}
    registry.by_name = {}
    for aid, row in registry.by_id.items():
        for name in [row.get("name", ""), *(row.get("aliases") or "").split("|")]:
            if name.strip():
                registry.by_name.setdefault(match_key(name), set()).add(aid)
    if args.source == "live":
        if dns("itunes.apple.com") != "dns_ok":
            atomic_json(out / "network_diagnostics.json", {
                "status": "blocked_before_http", "host": "itunes.apple.com",
                "dns": dns("itunes.apple.com"), "live_api_calls": 0,
                "explanation": "DNS failure before TLS/HTTP; credentials and API responses not tested"})
            raise RuntimeError("itunes.apple.com DNS failed before HTTP; no live API claim or credential diagnosis")
        policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
        limiter = RateLimiter(ROOT / "data/discovery/itunes-rate.state", requests_per_minute=15)
        http = HTTPClient(timeout=10, retries=2, request_budget=args.api_budget, before_request=limiter.acquire)
        adapter = ITunesAdapter(http=http, limiter=limiter, policy=policy,
                                cache_dir=ROOT / "data/discovery/itunes",
                                checkpoint=out / "itunes_checkpoint.json", limit=200)
    else:
        adapter = SourceCheckpointReplay(source)
    checkpoint = out / "bfs_checkpoint.json"
    if args.resume and checkpoint.exists():
        saved_preview = json.loads((out / "preview.json").read_text(encoding="utf-8"))
        graph.nodes = {n["id"]: n for n in saved_preview["nodes"]}
        graph.edges = {(e["source"], e["relation"], e["target"], e.get("stage_scope") or e.get("competition_id") or ""): e
                       for e in saved_preview["edges"]}
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        bfs_state = saved.get("bfs", saved)
        if "nodes" in saved:
            graph.nodes = {n["id"]: n for n in saved["nodes"]}
            graph.edges = {(e["source"], e["relation"], e["target"], e.get("stage_scope") or e.get("competition_id") or ""): e
                           for e in saved["edges"]}
        bfs = DualSeedBFS(graph, registry, state=bfs_state, max_depth=2, max_songs_per_turn=20)
    else:
        bfs = DualSeedBFS(graph, registry, max_depth=2, max_songs_per_turn=20)
        for p in priorities:
            aid = p["locked_itunes_artist_id"]
            if aid:
                bfs.enqueue(aid, source="seed", path=["itunes:artist:" + aid])
    identity_search = []
    if args.source == "live" and not args.resume:
        for p in priorities:
            if p["locked_itunes_artist_id"]:
                continue
            found = {}
            for alias in [p["name"], *(p["aliases"] or "").split("|")]:
                if not alias.strip():
                    continue
                try:
                    for row in adapter.search_artist(alias):
                        if row.get("artistId"):
                            found[str(row["artistId"])] = row
                except APIError as exc:
                    identity_search.append({"name": p["name"], "query": alias, "status": "api_error:" + exc.category})
                    break
            for aid, row in found.items():
                identity_search.append({"name": p["name"], "query": p["name"] + "|" + p["aliases"],
                                        "candidate_itunes_ids": aid, "candidate_name": row.get("artistName", ""),
                                        "candidate_url": row.get("artistLinkUrl", ""),
                                        "status": "needs_contextual_identity_review"})
    steps = 0
    while bfs.state["frontier"] and steps < args.max_steps:
        bfs.step(adapter)
        steps += 1
        atomic_json(checkpoint, {"bfs": bfs.state, "nodes": list(graph.nodes.values()),
                                 "edges": list(graph.edges.values())})
    graph.validate()
    if not baseline_nodes <= graph.nodes.keys() or not baseline_edges <= graph.edges.keys():
        raise ValueError("Baseline preservation failed")
    preview = {"run_id": args.run_id, "scope": "fresh_rebuild_v1_private", "baseline_run_id": BASE,
               "nodes": list(graph.nodes.values()), "edges": list(graph.edges.values())}
    metrics = graph.metrics()
    identity_candidate_counts = dict(Counter(row["name"] for row in identity_search
                                     if row.get("status") == "needs_contextual_identity_review"))
    metrics.update({"run_id": args.run_id, "baseline_run_id": BASE, "baseline_nodes_preserved": len(baseline_nodes),
                    "baseline_edges_preserved": len(baseline_edges), "new_artists": sum(n["type"] == "Artist" and n["id"] not in baseline_nodes for n in graph.nodes.values()),
                    "new_studio_songs": sum(n["type"] == "Song" and n.get("version") != "competition_live" and n["id"] not in baseline_nodes for n in graph.nodes.values()),
                    "new_live_songs": sum(n["type"] == "Song" and n.get("version") == "competition_live" and n["id"] not in baseline_nodes for n in graph.nodes.values()),
                    "new_albums": sum(n["type"] == "Album" and n["id"] not in baseline_nodes for n in graph.nodes.values()),
                    "new_edges_by_relation": dict(Counter(e[1] for e in graph.edges.keys() - baseline_edges)),
                    "source_mode": "live_itunes" if args.source == "live" else "retained_v5_source_record_replay",
                    "live_api_calls": http.stats if args.source == "live" else 0,
                    "replay_operations": dict(adapter.calls) if args.source != "live" else {},
                    "dns": {h: dns(h) for h in ("itunes.apple.com", "vi.wikipedia.org", "www.wikidata.org", "query.wikidata.org")},
                    "competition_registry_seasons": len(seasons),
                    "competition_materialized_seasons": sum(n["type"] == "Competition" for n in graph.nodes.values()),
                    "competition_unresolved_seasons": [s["series_name"] + " S" + s["season"] for s in seasons if s["source_status"] != "baseline_materialized"],
                    "bfs_steps": steps, "bfs_queue_remaining": len(bfs.state["frontier"]),
                    "visited_this_run": len(bfs.state["visited_artist_ids"]),
                    "artist_crawled_this_run": len(bfs.state["visited_artist_ids"]),
                    "artist_depth_distribution": dict(Counter(str(n.get("bfs_depth", "unknown")) for n in graph.nodes.values()
                                                         if n["type"] == "Artist")),
                    "new_artist_depth_distribution": dict(Counter(str(n.get("bfs_depth", "unknown")) for n in graph.nodes.values()
                                                             if n["type"] == "Artist" and n["id"] not in baseline_nodes)),
                    "retained_v5_frontier_count": len(source.get("frontier", [])),
                    "candidate_review_count": len(bfs.state["review"]) + len(identity_search),
                    "identity_search_candidate_counts": identity_candidate_counts,
                    "rights": "iTunes-derived preview remains private; redistribution and durable public reuse pending review",
                    "neo4j_import_status": "not_requested"})
    preview["metrics"] = metrics
    atomic_json(out / "preview.json", preview)
    atomic_json(out / "metrics.json", metrics)
    write_csv(out / "nodes.csv", preview["nodes"], sorted({k for n in preview["nodes"] for k in n}))
    write_csv(out / "edges.csv", preview["edges"], sorted({k for e in preview["edges"] for k in e}))
    coverage = artist_coverage(graph, bfs, priorities)
    write_csv(out / "artist_discography_coverage.csv", coverage, list(coverage[0]))
    name_nodes = defaultdict(list)
    for n in graph.nodes.values():
        if n["type"] == "Artist":
            name_nodes[match_key(n["name"])].append(n)
    recovery = []
    candidates = []
    for p in priorities:
        matches = name_nodes.get(match_key(p["name"]), [])
        selected = next((n for n in matches if str(n.get("itunes_artist_id")) == p["locked_itunes_artist_id"] and p["locked_itunes_artist_id"]), None)
        if not selected and len(matches) == 1:
            selected = matches[0]
        if selected and p["locked_itunes_artist_id"]:
            reason = "locked_id_live_crawled" if args.source == "live" and p["locked_itunes_artist_id"] in bfs.state["visited_artist_ids"] else "locked_id_replayed"
        elif selected:
            reason = "existing_source_scoped_artist_itunes_candidates_unresolved" if args.source == "live" and identity_candidate_counts.get(p["name"]) else "existing_source_scoped_artist_no_itunes_id"
        elif args.source == "live":
            reason = "itunes_candidates_need_contextual_review" if identity_candidate_counts.get(p["name"]) else "no_itunes_candidate_found"
        else:
            reason = "identity_unresolved_replay_has_no_search"
        recovery.append({**p, "artist_id": selected["id"] if selected else "", "status": reason,
                         "studio_songs": next((r["unique_studio_song_count"] for r in coverage if selected and r["artist_id"] == selected["id"]), 0)})
        candidates.append({"name": p["name"], "aliases": p["aliases"], "candidate_itunes_ids": p["locked_itunes_artist_id"],
                           "selected_identity": selected["id"] if selected else "", "status": reason,
                           "reason": p["reason"]})
    write_csv(out / "missing_artist_recovery.csv", recovery, list(recovery[0]))
    write_csv(out / "artist_identity_candidates.csv", candidates + identity_search,
              list(candidates[0]) + ["query", "candidate_name", "candidate_url"])
    write_csv(out / "unresolved_identities.csv", [r for r in candidates if not r["status"].startswith("locked_id")], list(candidates[0]))
    frontier_audit = [{**x, "status": "queued_v14"} for x in bfs.state["frontier"]]
    frontier_audit += [{**x, "status": "retained_v5_frontier_needs_identity_and_source_review"}
                       for x in source.get("frontier", []) if x.get("artist_id") not in bfs.state["visited_artist_ids"]]
    write_csv(out / "bfs_frontier_audit.csv", frontier_audit,
              ["artist_id", "depth", "stage", "source", "path", "status"])
    write_csv(out / "collaborator_paths.csv", [{"path": p} for p in bfs.state["discovery_paths"]], ["path"])
    competitions = {n["id"]: n for n in graph.nodes.values() if n["type"] == "Competition"}
    comp_edges = defaultdict(Counter)
    for e in graph.edges.values():
        if e["target"] in competitions:
            comp_edges[e["target"]][e["relation"]] += 1
        elif e.get("competition_id") in competitions:
            comp_edges[e["competition_id"]][e["relation"]] += 1
    season_rows = []
    for s in seasons:
        match = next((n for n in competitions.values() if match_key(n.get("series_name", "")) == match_key(s["series_name"]) and str(n.get("season")) == s["season"]), None)
        counts = comp_edges[match["id"]] if match else Counter()
        season_rows.append({**s, "competition_id": match["id"] if match else "", "materialized": bool(match),
                            "contestant_edges": counts["CONTESTANT_IN"], "coach_edges": counts["COACH_IN"],
                            "judge_edges": counts["JUDGE_IN"], "stage_edges": counts["STAGE_OF"],
                            "live_song_count": sum(n["type"] == "Song" and n.get("competition_id") == match["id"] for n in graph.nodes.values()) if match else 0,
                            "completion_status": "baseline_partial_source_coverage_unknown" if match else "needs_live_source_resolution"})
    write_csv(out / "competition_season_coverage.csv", season_rows, list(season_rows[0]))
    for filename, columns in (("competition_participant_coverage.csv", ["series_name", "season", "resolved_participants", "contestant_edges", "unresolved_identities"]),
                              ("competition_stage_coverage.csv", ["series_name", "season", "stage_edges", "live_song_count", "source_status"]),
                              ("live_song_performer_coverage.csv", ["series_name", "season", "live_song_count", "songs_with_performer", "source_status"])):
        rows = []
        for r in season_rows:
            cid = r["competition_id"]
            song_ids = {n["id"] for n in graph.nodes.values() if n["type"] == "Song" and n.get("competition_id") == cid} if cid else set()
            performers = {e["target"] for e in graph.edges.values() if e["relation"] == "PERFORMED" and e["target"] in song_ids}
            rows.append({"series_name": r["series_name"], "season": r["season"],
                         "resolved_participants": r["contestant_edges"], "contestant_edges": r["contestant_edges"],
                         "unresolved_identities": "unknown", "stage_edges": r["stage_edges"],
                         "live_song_count": r["live_song_count"], "songs_with_performer": len(performers),
                         "source_status": r["completion_status"]})
        write_csv(out / filename, rows, columns)
    acceptance = {"baseline_nodes_preserved": baseline_nodes <= graph.nodes.keys(),
                  "baseline_edges_preserved": baseline_edges <= graph.edges.keys(),
                  "no_event_or_catalog_links": all(n["type"] != "Event" for n in graph.nodes.values()) and all(e["relation"] != "VMGCatalogLink" for e in graph.edges.values()),
                  "no_dangling_or_duplicate_ids": graph.validate(),
                  "ten_competition_seasons_materialized": metrics["competition_materialized_seasons"] == 10,
                  "live_api_pilot_succeeded": False,
                  "neo4j_readback_succeeded": False}
    atomic_json(out / "acceptance.json", acceptance)
    atomic_json(out / "import_receipt.json", {"status": "not_imported", "reason": "import_not_requested_in_run_v14",
                                              "run_id": args.run_id})
    lines = [f"# VietMusicGraph V1.4 — {args.run_id}", "", "## Kết quả thực thi", "",
             f"- Baseline: {len(baseline_nodes)} nodes / {len(baseline_edges)} edges, bảo toàn 100% ID và cạnh.",
             f"- Preview: {metrics['nodes']} nodes / {metrics['edges']} edges; +{metrics['new_artists']} Artist, +{metrics['new_studio_songs']} studio Song, +{metrics['new_albums']} Album.",
             f"- Nguồn chạy: {metrics['source_mode']}; live API calls: {metrics['live_api_calls']}. Replay không chứng minh catalog hiện tại đầy đủ.",
             f"- Competition: {metrics['competition_materialized_seasons']}/10 mùa materialized; 5 mùa mới chỉ ở registry, chưa có nguồn API xác minh.",
             "- Neo4j: chưa import trong run này; không suy ra lỗi DNS Neo4j từ việc chưa yêu cầu import. Snapshot V1.3 không thay đổi.", "", "## Priority Artist", ""]
    lines += [f"- {r['name']}: {r['status']}; studio Song hiện thấy {r['studio_songs']}." for r in recovery]
    lines += ["", "## Giới hạn chất lượng", "", "- Fixed-role PERFORMED/PRODUCED mới là inferred_candidate, không phải credit được xác minh.",
              "- Artist có source-scoped Wikipedia identity chưa đồng nghĩa với profile iTunes đúng.",
              "- Không khẳng định discography complete nếu lookup chạm 200 hoặc thiếu storefront/source.",
              "- Năm mùa Competition mới chưa được crawler V1.4 truy xuất; đây là phần chưa triển khai, không phải bằng chứng API lỗi.",
              "- iTunes live search chỉ tạo candidate profiles. Cần đối chiếu track, alias và nguồn độc lập trước khi khóa ID.",
              "- Quyền tái sử dụng metadata iTunes vẫn pending cho private preview.", "", "## Tiếp tục trên Terminal có mạng", "",
              "Chạy pilot live riêng sau khi kiểm tra source rights; chỉ import Neo4j khi đã xem preview và provenance.", ""]
    (out / "smoke_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("nodes", "edges", "new_artists", "new_studio_songs", "new_albums", "competition_materialized_seasons", "live_api_calls")}, ensure_ascii=False))
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default=RUN)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-steps", type=int, default=100)
    parser.add_argument("--source", choices=["replay", "live"], default="replay")
    parser.add_argument("--api-budget", type=int, default=30)
    run(parser.parse_args())
