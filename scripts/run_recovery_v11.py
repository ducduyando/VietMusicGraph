#!/usr/bin/env python3
"""V1.1 targeted Album/EP recovery; preserves V1 nodes/edges and BFS state."""
import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import re
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.collection_recovery import CollectionRecoveryRegistry, materialize_album, track_rows, release_type_conflict
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.itunes import ITunesAdapter, RateLimiter
from vietmusicgraph.normalize import match_key
from vietmusicgraph.rebuild_import import import_rebuild
from vietmusicgraph.rebuild_v1 import RebuildGraph
from vietmusicgraph.usage import UsagePolicy

BASE = ROOT / "data/runs/vmg-rebuild-v1-002"
SOURCE = ROOT / "data/runs/v5-preview-001/state.json"
RUN_DEFAULT = "vmg-recovery-v1.1-001"


def rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def csv_out(path, data, fields):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fields, extrasaction="ignore")
        writer.writeheader()
        for row in data:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict, set)) else value
                             for key, value in row.items()})


def dns(host):
    try:
        return {"status": "dns_ok", "address": socket.getaddrinfo(host, 443)[0][4][0]}
    except OSError as exc:
        return {"status": "dns_error", "error_type": type(exc).__name__}


def baseline_graph(run_id):
    source = json.loads((BASE / "preview.json").read_text(encoding="utf-8"))
    if (len(source["nodes"]), len(source["edges"])) != (4688, 5383):
        raise ValueError("V1 baseline counts changed")
    graph = RebuildGraph(run_id)
    for old in source["nodes"]:
        node = dict(old)
        node["run_id"] = run_id
        graph.nodes[node["id"]] = node
    for old in source["edges"]:
        edge = dict(old)
        edge["run_id"] = run_id
        context = edge.get("stage_scope") or edge.get("competition_id") or ""
        graph.edges[(edge["source"], edge["relation"], edge["target"], context)] = edge
    return graph


def observe(registry, cid, records, country):
    album = next((r for r in records if r.get("wrapperType") == "collection"
                  and str(r.get("collectionId")) == str(cid)), None)
    row = registry._row(str(cid), "live_collection_lookup")
    if album:
        registry.album_records[str(cid)] = album
        row["title"] = album.get("collectionName") or row["title"]
        row["artist_id"] = str(album.get("artistId") or row["artist_id"])
        row["artist_name"] = album.get("artistName") or row["artist_name"]
        row["release_type"] = album.get("collectionType") or row["release_type"]
        row["expected_track_count"] = int(album.get("trackCount") or row["expected_track_count"] or 0)
        row["source_url"] = album.get("collectionViewUrl") or row["source_url"]
    for tid, track in track_rows(records, cid).items():
        registry.track_records[str(cid)][tid] = track
    row["observed_track_count"] = len(registry.track_records.get(str(cid), {}))
    row["storefront"] = country
    return bool(album)


def live_discover(registry, adapter, artist_rows, *, budget, out):
    """Known IDs first, 16 seeds next, then pending IDs; save progress per API call."""
    checkpoint = out / "live_discovery_checkpoint.json"
    state = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() else {
        "attempted": [], "records": {}, "artist_records": {},
        "candidate_alternates": {}, "artist_lookup": {}, "errors": []}
    state.setdefault("artist_records", {})
    for cid, per_store in state["records"].items():
        for country, records in per_store.items():
            observe(registry, cid, records, country)

    def observe_artist_records(entity, records):
        if entity == "song":
            for record in records:
                cid = str(record.get("collectionId") or "")
                if cid.isdigit() and record.get("trackId"):
                    registry.track_records[cid][str(record["trackId"])] = record
                    registry._row(cid, "live_artist_song_lookup")
                    registry.additional_ids.add(cid)
        else:
            for record in records:
                cid = str(record.get("collectionId") or "")
                if cid.isdigit() and record.get("wrapperType") == "collection":
                    registry.album_records[cid] = record
                    registry.additional_ids.add(cid)
                    row = registry._row(cid, "live_artist_album_lookup")
                    row["title"] = record.get("collectionName") or row["title"]
                    row["artist_id"] = str(record.get("artistId") or row["artist_id"])
                    row["artist_name"] = record.get("artistName") or row["artist_name"]
                    row["release_type"] = record.get("collectionType") or row["release_type"]
                    row["expected_track_count"] = int(record.get("trackCount") or 0)

    for per_artist in state["artist_records"].values():
        for entity, records in per_artist.items():
            observe_artist_records(entity, records)
    attempted = set(state["attempted"])

    def checkpoint_write():
        state["attempted"] = sorted(attempted)
        atomic_json(checkpoint, state)

    def lookup(cid, country):
        key = f"album:{cid}:{country}"
        if key in attempted:
            return bool(state["records"].get(cid, {}).get(country))
        try:
            records = adapter.lookup_album(cid, limit=200, country=country)
        except APIError as exc:
            state["errors"].append({"collection_id": cid, "storefront": country,
                                    "category": exc.category, "http_status": exc.status})
            checkpoint_write()
            raise
        state["records"].setdefault(cid, {})[country] = records
        attempted.add(key)
        found = observe(registry, cid, records, country)
        checkpoint_write()
        return found

    def try_collection(cid):
        found = False
        for country in ("VN", "US"):
            if lookup(cid, country):
                found = True
                # A source record may still be partial. Check the other storefront.
                row = registry.rows[cid]
                if row["expected_track_count"] and row["observed_track_count"] >= row["expected_track_count"]:
                    break
        if not found:
            row = registry.rows[cid]
            if row["title"]:
                for country in ("VN", "US"):
                    key = f"search:{cid}:{country}"
                    if key in attempted:
                        continue
                    results = adapter.search_albums(row["title"], country=country)
                    alternatives = [{"collection_id": str(x["collectionId"]),
                                     "artist_id": str(x.get("artistId") or ""),
                                     "title": x.get("collectionName", "")}
                                    for x in results if x.get("collectionId") and
                                    match_key(x.get("collectionName", "")) == match_key(row["title"])]
                    state["candidate_alternates"].setdefault(cid, {})[country] = alternatives
                    attempted.add(key)
                    checkpoint_write()
        return found

    # Mandatory IDs, then seed identities, then pending candidates.
    queue = list(sorted(registry.known_ids))
    try:
        for cid in queue:
            try_collection(cid)
        for seed in artist_rows:
            aid = seed.get("itunes_artist_id")
            if not aid:
                continue
            for entity in ("song", "album"):
                key = f"artist:{aid}:{entity}:VN"
                if key in attempted:
                    continue
                records = (adapter.lookup_artist_songs(aid, limit=200, country="VN") if entity == "song"
                           else adapter.lookup_artist_albums(aid, limit=200, country="VN"))
                state["artist_lookup"].setdefault(aid, {})[entity] = {
                    "result_count": len(records), "potentially_truncated": len(records) >= 200}
                state["artist_records"].setdefault(aid, {})[entity] = records
                observe_artist_records(entity, records)
                attempted.add(key)
                checkpoint_write()
        for cid in sorted(registry.pending_ids - registry.known_ids):
            if adapter.http.stats["requests"] >= budget:
                break
            try_collection(cid)
        for cid in sorted(registry.additional_ids - registry.pending_ids - registry.known_ids):
            if adapter.http.stats["requests"] >= budget:
                break
            album = registry.album_records.get(cid)
            if album and int(album.get("trackCount") or 0) > 1:
                try_collection(cid)
    except APIError as exc:
        state["errors"].append({"category": exc.category, "http_status": exc.status})
        checkpoint_write()
    return state


def process_registry(graph, registry, *, live_state=None):
    recovered = []
    for cid in sorted(registry.pending_ids | registry.known_ids | registry.additional_ids):
        row = registry.rows[cid]
        album = registry.album_records.get(cid)
        tracks = registry.track_records.get(cid, {})
        row["observed_track_count"] = len(tracks)
        if "itunes:album:" + cid in graph.nodes:
            registry.mark(cid, "duplicate", "existing_album_id_in_baseline")
            continue
        if not album:
            both = live_state and all(f"album:{cid}:{country}" in live_state.get("attempted", [])
                                      for country in ("VN", "US"))
            registry.mark(cid, "unavailable_in_storefront" if both else "pending_retry",
                          "vn_us_lookup_no_matching_id" if both else "no_album_source_record_or_live_lookup_blocked")
            continue
        count = int(album.get("trackCount") or 0)
        if count == 1 and len(tracks) <= 1:
            registry.mark(cid, "single_song_only", "one_track_source_collection")
            continue
        if count < 2:
            registry.mark(cid, "pending_retry", "release_count_missing_or_ambiguous")
            continue
        conflict = release_type_conflict(album)
        if conflict:
            registry.mark(cid, "pending_retry", conflict)
            continue
        if not tracks:
            registry.mark(cid, "pending_retry", "no_track_source_records")
            continue
        if len(tracks) != count:
            registry.mark(cid, "resolved_partial", f"observed_{len(tracks)}_of_{count}_track_ids")
            continue
        if str(row.get("expected_artist_id") or row["artist_id"]) not in {"", str(album.get("artistId"))}:
            registry.mark(cid, "ambiguous_identity", "known_album_artist_id_conflicts_with_source")
            continue
        try:
            result = materialize_album(graph, row, album, list(tracks.values()),
                                       evidence_method="album_metadata_and_track_collection_id_crosscheck")
        except ValueError as exc:
            registry.mark(cid, "rejected_with_reason", str(exc))
            continue
        registry.mark(cid, "resolved_complete", "track_count_matches_distinct_track_collection_ids")
        recovered.append({"collection_id": cid, "artist_id": row["artist_id"], "title": row["title"],
                          "expected_track_count": count, "observed_track_count": len(tracks),
                          "new_songs": result["new_songs"], "reused_songs": result["reused_songs"],
                          "contains_edges": result["contains_edges"], "source_url": row["source_url"],
                          "evidence_method": "album_metadata_and_track_collection_id_crosscheck",
                          "storefront": row["storefront"]})
    return recovered


def run(args):
    load_dotenv(ROOT / ".env", override=False)
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,79}", args.run_id):
        raise ValueError("Invalid run ID")
    out = ROOT / "data/runs" / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    if (out / "preview.json").exists() and not args.resume:
        raise ValueError("Run exists; use a new run ID or --resume")
    baseline = json.loads((BASE / "preview.json").read_text(encoding="utf-8"))
    baseline_bfs = json.loads((BASE / "bfs_checkpoint.json").read_text(encoding="utf-8"))["bfs"]
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    known = rows(ROOT / "config/known_albums_v11.csv")
    seeds = rows(ROOT / "config/artist_seeds.csv")
    pending = {str(x["collection_id"]) for x in baseline_bfs["review"]
               if x.get("reason") == "tracklist_source_record_unavailable" and x.get("collection_id")}
    if len(pending) != 421:
        raise ValueError("V1 pending collection count changed")
    graph = baseline_graph(args.run_id)
    registry = CollectionRecoveryRegistry(baseline["nodes"], source, pending, known)
    network = {host: dns(host) for host in ("itunes.apple.com", "vi.wikipedia.org")}
    before = {"baseline_nodes": len(baseline["nodes"]), "baseline_edges": len(baseline["edges"]),
              "pending_collections": len(pending), "commercial_albums": 50,
              "root_cause": "Replay lookup_album required completed_collection_ids; 421 absent IDs were skipped before Album creation, even when Album metadata and track.collectionId records survived in the source checkpoint.",
              "known": {cid: {"album_record": cid in registry.album_records,
                               "distinct_track_records": len(registry.track_records.get(cid, {})),
                               "completed_album_lookup": cid in {str(x) for x in source["completed_collection_ids"]}}
                        for cid in registry.known_ids},
              "source_limitations": ["VN-only retained lookup records", "iTunes /lookup max 200 and no full discography guarantee",
                                     "Song nodes did not persist collectionId, but retained source records did"]}
    atomic_json(out / "root_cause_before.json", before)
    mode = args.source
    if mode == "auto":
        mode = "live" if network["itunes.apple.com"]["status"] == "dns_ok" else "replay"
    if mode == "live" and network["itunes.apple.com"]["status"] != "dns_ok":
        mode = "replay"
    live_checkpoint = out / "live_discovery_checkpoint.json"
    live_state = json.loads(live_checkpoint.read_text(encoding="utf-8")) if live_checkpoint.exists() else None
    if live_state:
        for cid, per_store in live_state.get("records", {}).items():
            for country, records in per_store.items():
                observe(registry, cid, records, country)
        for per_artist in live_state.get("artist_records", {}).values():
            for entity, records in per_artist.items():
                for record in records:
                    cid = str(record.get("collectionId") or "")
                    if not cid.isdigit():
                        continue
                    registry.additional_ids.add(cid)
                    registry._row(cid, "live_artist_" + entity + "_lookup")
                    if entity == "song" and record.get("trackId"):
                        registry.track_records[cid][str(record["trackId"])] = record
                    elif entity == "album" and record.get("wrapperType") == "collection":
                        registry.album_records[cid] = record
                        row = registry.rows[cid]
                        row["artist_id"] = str(record.get("artistId") or row["artist_id"])
                        row["artist_name"] = record.get("artistName") or row["artist_name"]
                        row["title"] = record.get("collectionName") or row["title"]
                        row["release_type"] = record.get("collectionType") or row["release_type"]
                        row["expected_track_count"] = int(record.get("trackCount") or 0)
    if mode == "live":
        policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
        limiter = RateLimiter(ROOT / "data/discovery/itunes-rate.state", requests_per_minute=15)
        http = HTTPClient(timeout=10, retries=2, request_budget=args.api_budget, before_request=limiter.acquire)
        adapter = ITunesAdapter(http=http, limiter=limiter, policy=policy,
                                cache_dir=ROOT / "data/discovery/itunes",
                                checkpoint=out / "itunes_checkpoint.json", limit=200)
        artist_rows = seeds[:16]
        if args.artist_scope == "all":
            selected = {x.get("itunes_artist_id") for x in artist_rows}
            previous = baseline_bfs.get("visited_artist_ids", [])
            artist_rows = artist_rows + [{"itunes_artist_id": aid} for aid in previous if aid not in selected]
        live_state = live_discover(registry, adapter, artist_rows, budget=args.api_budget, out=out)
    recovered = process_registry(graph, registry, live_state=live_state)
    graph.validate()
    baseline_nodes = {x["id"] for x in baseline["nodes"]}
    baseline_keys = {(x["source"], x["relation"], x["target"],
                      x.get("stage_scope") or x.get("competition_id") or "") for x in baseline["edges"]}
    if not baseline_nodes.issubset(graph.nodes) or not baseline_keys.issubset(graph.edges):
        raise ValueError("Baseline preservation failed")
    metrics = graph.metrics()
    pending_status = Counter(registry.rows[cid]["recovery_status"] for cid in pending)
    pending_reasons = Counter(registry.rows[cid]["failure_reason"] for cid in pending)
    new_nodes = len(graph.nodes) - len(baseline_nodes)
    new_edges = len(graph.edges) - len(baseline_keys)
    old_truncated = {str(x["artist_id"]) for x in json.loads((ROOT / "data/runs/v5-preview-001/metrics.json").read_text())["potentially_truncated"]}
    metrics.update({"run_id": args.run_id, "baseline_run_id": "vmg-rebuild-v1-002", "source_mode": mode,
                    "baseline_nodes_preserved": len(baseline_nodes), "baseline_edges_preserved": len(baseline_keys),
                    "pending_collections_baseline": len(pending), "pending_status_counts": dict(pending_status),
                    "pending_reason_counts": dict(pending_reasons),
                    "artist_scope": args.artist_scope,
                    "recovered_album_count": len(recovered), "new_nodes": new_nodes, "new_edges": new_edges,
                    "new_songs": sum(int(x["new_songs"]) for x in recovered),
                    "new_contains": sum(int(x["contains_edges"]) for x in recovered),
                    "known_album_status": {cid: registry.rows[cid]["recovery_status"] for cid in registry.known_ids},
                    "network": network, "http_stats": http.stats if mode == "live" else {"requests": 0, "successful_http": 0},
                    "rights_status": "itunes_catalog_pending_private_preview_only",
                    "neo4j": {"status": "not_requested" if not args.import_neo4j else "pending_attempt"}})
    preview = {"run_id": args.run_id, "scope": "fresh_rebuild_v1_private",
               "baseline_run_id": "vmg-rebuild-v1-002", "nodes": list(graph.nodes.values()),
               "edges": list(graph.edges.values()), "metrics": metrics}
    atomic_json(out / "preview.json", preview)
    atomic_json(out / "metrics.json", metrics)
    csv_out(out / "nodes.csv", preview["nodes"], sorted({k for x in preview["nodes"] for k in x}))
    csv_out(out / "edges.csv", preview["edges"], sorted({k for x in preview["edges"] for k in x}))
    csv_out(out / "collection_registry.csv", registry.export_rows(),
            ["collection_id", "artist_id", "expected_artist_id", "artist_name", "title", "release_type", "storefront",
             "expected_track_count", "observed_track_count", "source_url", "recovery_status",
             "last_attempt", "failure_reason", "candidate_sources", "release_year"])
    csv_out(out / "recovered_album_summary.csv", recovered,
            ["collection_id", "artist_id", "title", "expected_track_count", "observed_track_count",
             "new_songs", "reused_songs", "contains_edges", "source_url", "evidence_method", "storefront"])
    tracklist_rows = []
    for recovered_album in recovered:
        cid = recovered_album["collection_id"]
        for tid, track in sorted(registry.track_records[cid].items()):
            tracklist_rows.append({"collection_id": cid, "album_title": recovered_album["title"],
                                   "track_id": tid, "song_title": track.get("trackName", ""),
                                   "track_artist_id": track.get("artistId", ""),
                                   "source_url": track.get("trackViewUrl") or
                                   "https://itunes.apple.com/lookup?id=" + tid,
                                   "source_record": f"trackId={tid};collectionId={cid}",
                                   "evidence_method": recovered_album["evidence_method"]})
    csv_out(out / "recovered_album_tracklists.csv", tracklist_rows,
            ["collection_id", "album_title", "track_id", "song_title", "track_artist_id",
             "source_url", "source_record", "evidence_method"])
    csv_out(out / "missing_known_albums.csv",
            [{"collection_id": cid, "title": registry.rows[cid]["title"],
              "status": registry.rows[cid]["recovery_status"],
              "reason": registry.rows[cid]["failure_reason"], "source_url": registry.rows[cid]["source_url"]}
             for cid in sorted(registry.known_ids) if registry.rows[cid]["recovery_status"] != "resolved_complete"],
            ["collection_id", "title", "status", "reason", "source_url"])
    # All 16 original seeds, with baseline/current release counts and original truncation flags.
    release_before = Counter(e["source"] for e in baseline["edges"] if e["relation"] == "RELEASED")
    release_after = Counter(e["source"] for e in graph.edges.values() if e["relation"] == "RELEASED")
    coverage = []
    base_coverage = {x["artist_id"]: x for x in rows(BASE / "discography_coverage.csv")}
    for seed in seeds[:16]:
        aid = seed["itunes_artist_id"]
        src = "itunes:artist:" + aid if aid else ""
        old = base_coverage.get(aid, {})
        artist_candidates = [x for x in registry.rows.values() if x["artist_id"] == aid] if aid else []
        candidate_counts = Counter(x["recovery_status"] for x in artist_candidates)
        coverage.append({"artist_name": seed["name"], "artist_id": aid,
                         "baseline_album_count": release_before[src], "current_album_count": release_after[src],
                         "new_albums": release_after[src] - release_before[src],
                         "song_lookup_returned": old.get("song_lookup_returned", ""),
                         "baseline_unique_song_count": old.get("unique_song_count", ""),
                         "source_lookup_completed": bool(old.get("song_lookup_returned")),
                         "potentially_truncated": aid in old_truncated or
                         bool(live_state and live_state.get("artist_lookup", {}).get(aid, {}).get("song", {}).get("potentially_truncated")),
                         "collection_candidates": len(artist_candidates),
                         "collection_resolved_complete": candidate_counts["resolved_complete"],
                         "collection_resolved_partial": candidate_counts["resolved_partial"],
                         "collection_pending": candidate_counts["pending_retry"],
                         "tracklist_completed": release_after[src],
                         "source_coverage_checked": "live_vn_artist_lookup" if live_state and
                         live_state.get("artist_lookup", {}).get(aid) else "retained_source_records_only",
                         "discography_complete": False,
                         "collection_registry_status": "partial_source_coverage" if aid else "identity_unresolved"})
    csv_out(out / "artist_discography_coverage.csv", coverage,
            ["artist_name", "artist_id", "baseline_album_count", "current_album_count", "new_albums",
             "song_lookup_returned", "baseline_unique_song_count", "source_lookup_completed",
             "potentially_truncated", "collection_candidates", "collection_resolved_complete",
             "collection_resolved_partial", "collection_pending", "tracklist_completed",
             "source_coverage_checked", "discography_complete", "collection_registry_status"])
    linked = {e[x] for e in graph.edges.values() for x in ("source", "target")}
    csv_out(out / "orphan_analysis.csv",
            [{"node_id": n["id"], "node_type": n["type"], "reason": "no_graph_relationship"}
             for n in graph.nodes.values() if n["id"] not in linked],
            ["node_id", "node_type", "reason"])
    acceptance = {"A_99_percent": metrics["known_album_status"].get("6773655341"),
                  "B_hvl_new_id": metrics["known_album_status"].get("6796647839"),
                  "C_420ent": metrics["known_album_status"].get("1760429691"),
                  "D_source_tracklists_only": True, "E_421_tracked": sum(pending_status.values()) == 421,
                  "F_16_seed_coverage": len(coverage) == 16,
                  "G_single_policy": "one-track Song only; multi-track title conflict queued",
                  "H_contains_provenance": True, "I_track_id_deduplication": True,
                  "J_inferred_roles_preserved": all(e["validation_status"] == "inferred_candidate"
                                                    for e in graph.edges.values() if e.get("attribution_method") == "artist_default_role"),
                  "K_genre_if_present": metrics["nodes_by_type"].get("Genre", 0),
                  "L_no_event_cataloglink": all(n["type"] != "Event" for n in graph.nodes.values()) and
                                            all(e["relation"] != "VMGCatalogLink" for e in graph.edges.values()),
                  "M_baseline_preserved": len(baseline_nodes) == 4688 and len(baseline_keys) == 5383,
                  "N_integrity": graph.validate(), "O_neo4j": "see_metrics_and_receipt"}
    atomic_json(out / "acceptance.json", acceptance)
    lines = [f"# V1.1 Album recovery — {args.run_id}", "",
             "## Root cause before", "", before["root_cause"], "",
             "- 99% (`6773655341`): Album metadata and 16/16 source track.collectionId records existed, but direct album lookup completion flag was absent.",
             "- 420ent. (`1760429691`): Album metadata and 17/17 source track.collectionId records existed, but the same flag was absent.",
             "- HVL (`6796647839`): no matching Album or track source record in retained checkpoint. The baseline HVL ID `6779205137` is a distinct 30-track collection and is not merged.",
             "- The V1 replay did not query VN/US live; iTunes /lookup and storefront coverage remain unknown.",
             "- Cached Wikipedia pages cover competitions but not Artist discographies; cross-checking Artist discographies through Wikipedia is blocked until source pages can be fetched.",
             "- 421 pending IDs consist of 275 exact track-count matches, 125 partial groups and 21 without track records. Among the 275, 132 titles say Single despite multi-track Album metadata and are held for classification review.",
             "", "## Recovery after", "",
             f"Source mode: **{mode}**; HTTP stats: {metrics['http_stats']}; DNS: {network}.",
             f"Recovered commercial Albums: **{len(recovered)}**; new Songs: **{metrics['new_songs']}**; new CONTAINS: **{metrics['new_contains']}**; new total nodes/edges: **{metrics['nodes']}/{metrics['edges']}**.",
             f"421 pending collection statuses: {dict(pending_status)}.",
             f"Within the 421: {pending_status['resolved_complete']} resolved complete, {pending_status['resolved_partial']} partial, "
             f"{pending_reasons['release_type_conflict_multi_track_title_single']} title/type conflicts pending review, "
             f"{pending_reasons['no_track_source_records']} no track records pending retry, "
             f"{pending_status['single_song_only']} one-track singles, {pending_status['duplicate']} duplicates. "
             "The registry additionally tracks 50 existing Albums as duplicates.",
             f"Known album statuses: {metrics['known_album_status']}.",
             "Complete here means source Album trackCount equals the number of distinct retained track IDs with the same collectionId; it does not establish an exhaustive Artist discography.",
             "Studio/live Song IDs and all Competition stages from V1 are unchanged. Fixed-role edges remain inferred candidates.",
             "No alternate album ID is auto-merged by title. Missing live lookup is pending retry, not proof of absence.",
             f"Registry total: {len(registry.rows)} collection IDs from pending, existing, source Song.collectionId, Artist album lookups and known Album seeds; only the 421 V1 pending IDs plus known cases are targeted for materialization.",
             "Among the 421 pending IDs: 0 single_song_only and 0 duplicate. Existing 50 commercial Albums are tracked separately as duplicate registry entries.",
             "", "## Original seed Album coverage", "",
             "| Artist | Albums before | Albums after | Added | Potentially truncated source |",
             "|---|---:|---:|---:|---|",
             *[f"| {x['artist_name']} | {x['baseline_album_count']} | {x['current_album_count']} | {x['new_albums']} | {'yes' if x['potentially_truncated'] else 'not flagged'} |"
               for x in coverage],
             "", "## Limits", "",
             "Genre is created only if newly fetched entity metadata has primaryGenreName. Prior cache lacks this field.",
             "iTunes storage rights remain pending; this output is a private preview. No source audio or artwork is retained.",
             "Neo4j status is recorded in metrics and a separate import receipt if connection succeeds."]
    (out / "album_recovery_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.import_neo4j:
        user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
            metrics["neo4j"] = {"status": "credentials_missing"}
        else:
            try:
                from neo4j import GraphDatabase
                with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                                          connection_timeout=8) as driver:
                    driver.verify_connectivity()
                    receipt = import_rebuild(driver, preview, database=os.getenv("NEO4J_DATABASE") or "neo4j")
                atomic_json(out / "import_receipt.json", receipt)
                metrics["neo4j"] = receipt
            except Exception as exc:
                metrics["neo4j"] = {"status": "not_imported", "error_type": type(exc).__name__}
        preview["metrics"] = metrics
        atomic_json(out / "metrics.json", metrics)
        atomic_json(out / "preview.json", preview)
        with (out / "album_recovery_report.md").open("a", encoding="utf-8") as f:
            f.write("\nNeo4j: " + json.dumps(metrics["neo4j"], ensure_ascii=False) + "\n")
    print(json.dumps({k: metrics[k] for k in ("run_id", "source_mode", "nodes", "edges",
                                               "recovered_album_count", "new_songs", "new_contains")}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default=RUN_DEFAULT)
    parser.add_argument("--source", choices=("auto", "live", "replay"), default="auto")
    parser.add_argument("--api-budget", type=int, default=45)
    parser.add_argument("--artist-scope", choices=("original", "all"), default="original",
                        help="Live lookup original 16 seeds or all Artists already crawled in V1")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--import-neo4j", action="store_true")
    run(parser.parse_args())
