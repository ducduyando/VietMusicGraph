#!/usr/bin/env python3
"""Independent role and Competition discovery pilots from immutable v6.1-R."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import re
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
from vietmusicgraph.usage import UsagePolicy
from vietmusicgraph.v62b_roles import MultiSourceRoleResolver, MusicBrainzSupplement
from vietmusicgraph.wikimedia_role_v62 import select_pilot

BASE = ROOT / "data/runs/v6.1-role-recovery-001"
V5 = ROOT / "data/runs/v5-preview-001/state.json"
WIKIDATA_PILOT = ROOT / "data/runs/v6.2-wikidata-pilot-001"
SOURCE_FILES = ("preview.json", "metrics.json", "unresolved_credits.csv", "checkpoint.json",
                "bfs_queue.csv", "discovery_paths.csv", "import_receipt.json")


def rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, data):
    data = list(data)
    fields = sorted({field for row in data for field in row}) or ["status"]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fields, extrasaction="ignore")
        writer.writeheader()
        for row in data:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                             for k, v in row.items()})


def hashes():
    return {name: hashlib.sha256((BASE / name).read_bytes()).hexdigest() for name in SOURCE_FILES}


def dns(host):
    try:
        return {"status": "dns_ok", "address": socket.getaddrinfo(host, 443)[0][4][0]}
    except OSError as exc:
        return {"status": "dns_error", "error_type": type(exc).__name__}


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v6.2b-preview-001")
    parser.add_argument("--pilot-count", type=int, default=40)
    parser.add_argument("--competition-artists", type=int, default=8)
    parser.add_argument("--mb-api-calls", type=int, default=100)
    parser.add_argument("--itunes-api-calls", type=int, default=30)
    parser.add_argument("--import-neo4j", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", args.run_id):
        parser.error("Invalid run ID")
    if not 30 <= args.pilot_count <= 50 or not 5 <= args.competition_artists <= 10:
        parser.error("Pilot size must be 30–50 associations and 5–10 Competition Artists")
    load_dotenv(ROOT / ".env", override=False)
    out = ROOT / "data/runs" / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    before = hashes()
    baseline = json.loads((BASE / "preview.json").read_text(encoding="utf-8"))
    associations = rows(BASE / "unresolved_credits.csv")
    record_index = json.loads(V5.read_text(encoding="utf-8"))["record_index"]
    if (len(baseline["nodes"]), len(baseline["edges"]), len(associations)) != (2016, 1014, 1437):
        raise ValueError("v6.1-R baseline counts changed")
    pilot = select_pilot(associations, baseline["nodes"], limit=args.pilot_count)
    write_csv(out / "role_pilot_selection.csv", pilot)
    pilot_keys = {r["artist_id"] + "|" + r["track_id"] for r in pilot}
    previous = json.loads((WIKIDATA_PILOT / "checkpoint.json").read_text(encoding="utf-8"))
    wd_negatives = {r["artist_id"] + "|" + r["song_id"] for r in previous.get("review", [])
                    if r.get("reason") == "no_exact_wikidata_track_id"} & pilot_keys
    network = {host: dns(host) for host in ("musicbrainz.org", "itunes.apple.com", "www.wikidata.org")}
    policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")

    # Pilot 1: use the completed 40-item Wikidata result as the exact-ID stage.
    role_state_path = out / "role_checkpoint.json"
    role_state = json.loads(role_state_path.read_text(encoding="utf-8")) if role_state_path.exists() else {}
    completed = set(role_state.get("completed_pairs", []))
    new_edges = list(role_state.get("new_edges", []))
    review = list(role_state.get("review", []))
    failures = Counter(role_state.get("failures", {}))
    role_stats = Counter(role_state.get("stats", {}))
    role_api_calls = role_state.get("api_calls", 0)
    role_http_success = role_state.get("successful_http", 0)
    contact = os.getenv("VMG_MUSICBRAINZ_CONTACT", "")
    role_status = "pilot_completed"
    if network["musicbrainz.org"]["status"] != "dns_ok":
        role_status = "musicbrainz_dns_error_before_http"
    elif role_state.get("retry_not_before", 0) > time.time():
        role_status = "musicbrainz_retry_after_pending"
    elif not policy.permitted("musicbrainz", "kg_storage"):
        role_status = "musicbrainz_rights_not_confirmed"
    elif not contact:
        role_status = "musicbrainz_contact_missing"
    else:
        limiter = RateLimiter(ROOT / "data/discovery/musicbrainz-rate.state", requests_per_minute=15)
        session = __import__("requests").Session()
        session.headers.update({"User-Agent": f"VietMusicGraph/6.2b ({contact})",
                                "Accept": "application/json"})
        http = HTTPClient(session=session, timeout=12, retries=2, max_wait=60,
                          request_budget=args.mb_api_calls, before_request=limiter.acquire)
        resolver = MultiSourceRoleResolver(baseline["nodes"], baseline["edges"] + new_edges,
                                           record_index, MusicBrainzSupplement(contact, http=http))
        for association in pilot:
            key = association["artist_id"] + "|" + association["track_id"]
            if key in completed:
                continue
            try:
                resolver.process(association)
            except APIError as exc:
                role_status = "musicbrainz_" + exc.category
                failures[exc.category] += 1
                review.append({"artist_id": association["artist_id"],
                               "song_id": association["track_id"],
                               "reason": role_status, "validation_status": "unresolved",
                               "http_status": exc.status,
                               "retry_after_seconds": exc.retry_after_seconds})
                atomic_json(role_state_path, {"completed_pairs": sorted(completed),
                            "new_edges": new_edges, "review": review,
                            "failures": dict(failures), "stats": dict(role_stats),
                            "api_calls": role_api_calls + http.stats["requests"],
                            "successful_http": role_http_success + http.stats["successful_http"],
                            "retry_not_before": time.time() + exc.retry_after_seconds
                            if exc.retry_after_seconds is not None else 0})
                break
            completed.add(key)
            new_edges.extend(resolver.new_edges)
            resolver.new_edges.clear()
            review.extend(resolver.review)
            resolver.review.clear()
            failures.update(resolver.failures)
            resolver.failures.clear()
            role_stats.update(resolver.stats)
            resolver.stats.clear()
            atomic_json(role_state_path, {"completed_pairs": sorted(completed),
                        "new_edges": new_edges, "review": review,
                        "failures": dict(failures), "stats": dict(role_stats),
                        "api_calls": role_api_calls + http.stats["requests"],
                        "successful_http": role_http_success + http.stats["successful_http"]})
        role_api_calls += http.stats["requests"]
        role_http_success += http.stats["successful_http"]
        atomic_json(role_state_path, {"completed_pairs": sorted(completed),
                    "new_edges": new_edges, "review": review,
                    "failures": dict(failures), "stats": dict(role_stats),
                    "api_calls": role_api_calls, "successful_http": role_http_success,
                    "retry_not_before": 0 if role_status == "pilot_completed" else
                    json.loads(role_state_path.read_text(encoding="utf-8")).get("retry_not_before", 0)})

    # Pilot 2 never waits for Pilot 1. Reuse real prior iTunes lookups first.
    queue = competition_discovery_queue(baseline["nodes"], baseline["edges"])
    chosen = [q for q in queue if q["itunes_artist_id"]][:args.competition_artists]
    write_csv(out / "competition_pilot_selection.csv", chosen)
    prior_proposals = json.loads((WIKIDATA_PILOT / "competition_catalog_proposals.json").read_text(encoding="utf-8"))
    proposals = {p["artist_id"]: {**p, "discovery_source": "v6.2_real_itunes_lookup_reused"}
                 for p in prior_proposals if p["artist_id"] in {q["artist_id"] for q in chosen}}
    competition_status = "pilot_completed"
    itunes_calls = 0
    itunes_success = 0
    if len(proposals) < len(chosen):
        if network["itunes.apple.com"]["status"] != "dns_ok":
            competition_status = "itunes_dns_error_before_http"
        else:
            adapter = ITunesAdapter(cache_dir=ROOT / "data/discovery/itunes", policy=policy,
                                    request_budget=args.itunes_api_calls)
            for artist in chosen:
                if artist["artist_id"] in proposals:
                    continue
                try:
                    found = competition_catalog_proposals([artist], adapter, max_artists=1)
                except APIError as exc:
                    competition_status = "itunes_" + exc.category
                    break
                if found:
                    proposals[artist["artist_id"]] = {**found[0], "discovery_source": "v6.2b_live_itunes_lookup"}
                    atomic_json(out / "competition_proposals.json", list(proposals.values()))
            itunes_calls = adapter.http.stats["requests"]
            itunes_success = adapter.http.stats["successful_http"]
    atomic_json(out / "competition_proposals.json", list(proposals.values()))
    write_csv(out / "role_review.csv", review)
    write_csv(out / "new_role_edges.csv", new_edges)
    resolved_pairs = {(e["source"], e["target"]) for e in new_edges}
    write_csv(out / "unresolved_credits.csv", [r for r in associations
                                               if (r["artist_id"], r["track_id"]) not in resolved_pairs])

    preview = {"run_id": args.run_id, "scope": "v62_role_resolution",
               "mode": "semantic_role_preview", "nodes": baseline["nodes"],
               "edges": baseline["edges"] + new_edges,
               "metrics": {"edges_by_relation": dict(Counter(e["relation"] for e in baseline["edges"] + new_edges))}}
    if (out / "import_receipt.json").exists() and (out / "preview.json").exists() and json.loads(
            (out / "preview.json").read_text(encoding="utf-8")) != preview:
        parser.error("Imported run immutable; choose a new run ID")
    atomic_json(out / "preview.json", preview)
    for name in ("checkpoint.json", "bfs_queue.csv", "discovery_paths.csv"):
        target = out / ("baseline_" + name)
        if not target.exists():
            target.write_bytes((BASE / name).read_bytes())
    baseline_ids = {n["id"] for n in baseline["nodes"]}
    touched_before = {i for e in baseline["edges"] for i in (e["source"], e["target"])}
    touched_after = {i for e in preview["edges"] for i in (e["source"], e["target"])}
    candidate_songs = {s for p in proposals.values() for s in p.get("song_candidates", [])}
    candidate_albums = {a for p in proposals.values() for a in p.get("album_candidates", [])}
    metrics = {"run_id": args.run_id, "baseline_run_id": "v6.1-role-recovery-001",
               "baseline_sha256": before, "nodes": len(preview["nodes"]),
               "semantic_edges": len(preview["edges"]), "baseline_nodes_preserved": len(baseline_ids),
               "baseline_edges_preserved": len(baseline["edges"]),
               "nodes_by_type": dict(Counter(n["type"] for n in preview["nodes"])),
               "edges_by_relation": dict(Counter(e["relation"] for e in preview["edges"])),
               "new_role_edges_by_type": dict(Counter(e["relation"] for e in new_edges)),
               "unresolved_associations": len(associations) - len(resolved_pairs),
               "orphan_nodes_before": len(baseline_ids - touched_before),
               "orphan_nodes_after": len(baseline_ids - touched_after),
               "role_pilot": {"selected": len(pilot), "completed": len(completed),
                              "status": role_status, "wikidata_exact_id_negatives_reused": len(wd_negatives),
                              "isrc_available": sum(bool(record_index.get(r["track_id"], {}).get("isrc")) for r in pilot),
                              "exact_external_supported_songs": len({e["target"] for e in new_edges
                                  if e.get("recording_match_method") == "musicbrainz_recording_mbid_exact"}),
                              "isrc_supported_songs": len({e["target"] for e in new_edges
                                  if e.get("recording_match_method") == "isrc_exact"}),
                              "context_supported_songs": len({e["target"] for e in new_edges
                                  if e.get("recording_match_method") in {
                                      "title_artist_duration_year_unique", "title_duration_year_unique_artist_unconfirmed"}}),
                              "recording_searches": role_stats["recording_searches"],
                              "recording_matches": role_stats["recording_matches"],
                              "credit_candidates": role_stats["credit_candidates_found"],
                              "credits_accepted": role_stats["credits_accepted"],
                              "credits_rejected": role_stats["credits_rejected"],
                              "failure_reasons": dict(failures),
                              "api_attempts": role_api_calls, "http_2xx": role_http_success},
               "competition_pilot": {"selected_artists": len(chosen),
                                     "itunes_id_eligible_artists": sum(bool(q["itunes_artist_id"]) for q in queue),
                                     "competition_artists_without_itunes_id": sum(not q["itunes_artist_id"] for q in queue),
                                     "artist_lookup_completed": len(proposals), "status": competition_status,
                                     "reused_real_lookups": sum(p["discovery_source"] == "v6.2_real_itunes_lookup_reused" for p in proposals.values()),
                                     "unique_song_candidates": len(candidate_songs),
                                     "new_song_candidates": len(candidate_songs - baseline_ids),
                                     "unique_album_candidates": len(candidate_albums),
                                     "new_album_candidates": len(candidate_albums - baseline_ids),
                                     "new_songs_materialized": 0, "new_albums_materialized": 0,
                                     "new_competition_stage_albums": 0,
                                     "verified_artist_song_edges": 0,
                                     "api_attempts": itunes_calls, "http_2xx": itunes_success,
                                     "reason_no_materialization": "catalog IDs alone do not prove role; iTunes storage rights pending"},
               "node_integrity": {"duplicate_ids": len(preview["nodes"]) - len(baseline_ids),
                                  "dangling_edges": sum(e["source"] not in baseline_ids or e["target"] not in baseline_ids
                                                        for e in preview["edges"]),
                                  "catalog_links": sum(e["relation"] == "VMGCatalogLink" for e in preview["edges"])},
               "network": network, "rights_status": {"musicbrainz_core": "CC0",
                                                       "itunes_catalog": "pending"},
               "neo4j_import": {"status": "not_requested"}}
    if args.import_neo4j and new_edges and len(completed) == len(pilot):
        from neo4j import GraphDatabase
        user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        if all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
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
        else:
            metrics["neo4j_import"] = {"status": "not_imported", "reason": "credentials_missing"}
    elif args.import_neo4j:
        metrics["neo4j_import"] = {"status": "not_imported", "reason": "no_verified_new_role_edges_or_pilot_incomplete"}
    if hashes() != before:
        raise RuntimeError("Baseline changed during v6.2b pilot")
    atomic_json(out / "metrics.json", metrics)
    report = ["# VietMusicGraph v6.2b pilot", "",
              "Baseline: v6.1-role-recovery-001; snapshots cũ không sửa.", "",
              f"- Nodes: {metrics['nodes']} (preserved {metrics['baseline_nodes_preserved']}/2016).",
              f"- Semantic edges: {metrics['semantic_edges']} (preserved {metrics['baseline_edges_preserved']}/1014).",
              f"- Orphans: {metrics['orphan_nodes_before']} → {metrics['orphan_nodes_after']}.",
              f"- Role pilot: {len(completed)}/{len(pilot)}, status `{role_status}`; "
              f"recording matches {role_stats['recording_matches']}, role credits {len(new_edges)}.",
              f"- Wikidata exact-ID negatives reused: {len(wd_negatives)}; ISRCs available: "
              f"{metrics['role_pilot']['isrc_available']}.",
              f"- Competition pilot: {len(proposals)}/{len(chosen)} Artists, status `{competition_status}`; "
              f"{len(candidate_songs)} Song IDs and {len(candidate_albums)} Album IDs discovered, "
              "0 role-supported new music nodes materialized.",
              f"- HTTP 2xx / attempts: role {role_http_success}/{role_api_calls}, "
              f"iTunes {itunes_success}/{itunes_calls} (cached prior lookups reported separately).",
              f"- Neo4j: `{metrics['neo4j_import']['status']}`.", "",
              "## Từng tầng đối chiếu recording", "",
              f"- Exact Wikidata P10110: {len(wd_negatives)}/{len(pilot)} negative results đã kiểm tra "
              "ở v6.2 và tái sử dụng; thiếu P10110 không chứng minh recording không tồn tại.",
              f"- ISRC trong metadata hiện có: {metrics['role_pilot']['isrc_available']}/{len(pilot)}; "
              "không tự tạo ISRC.",
              f"- MusicBrainz search: {role_stats['recording_searches']} searches, "
              f"{role_stats['recording_matches']} recording matches, "
              f"{role_stats['credit_candidates_found']} explicit role candidates; "
              f"trạng thái `{role_status}`.",
              "- Title + Artist + duration + release được dùng để đưa recording vào hàng đợi; "
              "chỉ MusicBrainz role relation với artist identity qua external link mới tạo edge.",
              "- Official credit pages: chưa có trang recording-specific được đối chiếu "
              "trong pilot này; không tuyên bố đã thử nguồn này.", "",
              "## Competition pilot độc lập", "",
              f"- Queue có {len(queue)} Artist; {metrics['competition_pilot']['itunes_id_eligible_artists']} "
              "có iTunes artistId và có thể lookup; các Artist còn lại cần identity resolution.",
              f"- Chọn {len(chosen)} Artist hợp lệ; {len(proposals)} đã có catalog proposals "
              f"({metrics['competition_pilot']['reused_real_lookups']} tái dùng lookup API thật từ v6.2).",
              f"- {len(candidate_songs)} Song IDs và {len(candidate_albums)} Album IDs là candidates. "
              "Không coi catalog IDs là performer/producer hoặc bài hát đã biểu diễn ở Competition.",
              "- Chưa có nguồn lineup/vòng xác minh, nên không tạo Album competition_stage "
              "hoặc Event. BFS scheduler/checkpoint gốc giữ nguyên.", "",
              "## Quyền và quyết định", "",
              "MusicBrainz core relationship facts: CC0 theo tài liệu chính thức. "
              "Quyền lưu iTunes catalog dài hạn còn pending; candidates không import. "
              "Không có VMGCatalogLink trong preview. Không báo đạt role resolution hoặc "
              "Competition expansion khi chưa có semantic edge mới.", "",
              "No catalog association is imported as a semantic credit. A 0-edge result after API "
              "completion requires source/matching reassessment, not a success claim.", "",
              "Sources: [MusicBrainz core license](https://musicbrainz.org/doc/MusicBrainz_Database), "
              "[API and rate limit](https://musicbrainz.org/doc/MusicBrainz_API), "
              "[Wikidata P10110](https://www.wikidata.org/wiki/Property:P10110)."]
    (out / "smoke_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps({"run_id": args.run_id, "nodes": metrics["nodes"], "semantic_edges": metrics["semantic_edges"],
                      "role_pilot": metrics["role_pilot"], "competition_pilot": metrics["competition_pilot"],
                      "neo4j_import": metrics["neo4j_import"]}, ensure_ascii=False, indent=2))
    return 0 if role_status == "pilot_completed" and competition_status == "pilot_completed" and new_edges else 2


if __name__ == "__main__":
    raise SystemExit(run())
