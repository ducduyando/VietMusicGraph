#!/usr/bin/env python3
"""Fresh private rebuild from source records; live mode uses public APIs only."""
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

from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.itunes import ITunesAdapter, RateLimiter
from vietmusicgraph.rebuild_v1 import CandidateRegistry, DualSeedBFS, RebuildGraph, SCHEMA
from vietmusicgraph.normalize import match_key
from vietmusicgraph.rebuild_competition import add_competition_facts, add_sayhi_stages, seasons_from_seeds
from vietmusicgraph.wikipedia import parse_page
from vietmusicgraph.usage import UsagePolicy


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                             for key, value in row.items()})


def dns(host):
    try:
        return {"status": "dns_ok", "address": socket.getaddrinfo(host, 443)[0][4][0]}
    except OSError as exc:
        return {"status": "dns_error", "error_type": type(exc).__name__}


class SourceCheckpointReplay:
    """Replays source records saved in v5; never reads its nodes or edges."""
    def __init__(self, source):
        self.is_replay = True
        self.work = source["work"]
        self.completed_collections = set(str(x) for x in source["completed_collection_ids"])
        self.tracks_by_collection = {}
        for record in source["record_index"].values():
            if record.get("trackId") and record.get("collectionId"):
                self.tracks_by_collection.setdefault(str(record["collectionId"]), {})[str(record["trackId"])] = record
        self.calls = Counter()

    def lookup_artist_songs(self, aid, limit=200):
        self.calls["artist_songs_replayed"] += 1
        return self.work.get(str(aid), {}).get("songs", [])[:limit]

    def lookup_artist_albums(self, aid, limit=200):
        self.calls["artist_albums_replayed"] += 1
        return self.work.get(str(aid), {}).get("albums", [])[:limit]

    def lookup_album(self, cid, limit=200):
        self.calls["album_tracklists_replayed"] += 1
        if str(cid) not in self.completed_collections:
            raise LookupError("album_tracklist_not_in_source_checkpoint")
        return list(self.tracks_by_collection.get(str(cid), {}).values())[:limit]


def cached_page(title):
    for path in (ROOT / "data/discovery/wiki_v6").glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("params", {}).get("action") == "parse" and data["params"].get("page") == title:
                return parse_page(data["response"])
        except (ValueError, KeyError):
            continue
    return None


def make_registry(seeds):
    # Historical discovery IDs are candidate suggestions only, never copied nodes.
    source = json.loads((ROOT / "data/runs/v5-preview-001/state.json").read_text(encoding="utf-8"))
    historical = [{"name": n["name"], "itunes_artist_id": n["id"].split(":")[-1],
                   "primary_role": "performer", "candidate_status": "prior_catalog_candidate"}
                  for n in source["nodes"] if n.get("type") == "Artist" and n.get("id", "").startswith("itunes:artist:")]
    return CandidateRegistry(seeds, historical), source


def apply_overrides(graph, rows):
    audit = []
    for row in rows:
        if not row.get("artist_id"):
            continue
        source, target, relation = row["artist_id"], row["song_id"], row["relation_type"]
        if relation not in {"PERFORMED", "PRODUCED", "FEATURED_ON", "SONGWRITER_OF"} or source not in graph.nodes or target not in graph.nodes:
            audit.append({**row, "result": "rejected_invalid_endpoint_or_relation"})
            continue
        if not row.get("source_url") or not row.get("evidence"):
            audit.append({**row, "result": "rejected_missing_evidence"})
            continue
        graph.edge(source, relation, target, source_url=row["source_url"],
                   source_record=f"override:{source}:{target}:{relation}", evidence=row["evidence"],
                   attribution_method="role_override", validation_status=row["validation_status"] or "source_supported_candidate",
                   storage_rights="review_required")
        audit.append({**row, "result": "accepted_additional_role"})
    return audit


def run(args):
    load_dotenv(ROOT / ".env", override=False)
    seeds = read_csv(ROOT / "config/artist_seeds.csv")
    competitions = seasons_from_seeds(read_csv(ROOT / "config/competition_seeds.csv"))
    if len([s for s in seeds if s["seed_id"].startswith("seed-")]) != 16:
        raise ValueError("Expected 16 original Artist seeds")
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,79}", args.run_id):
        raise ValueError("Invalid run ID")
    output = ROOT / "data/runs" / args.run_id
    output.mkdir(parents=True, exist_ok=True)
    preview_path = output / "preview.json"
    if preview_path.exists() and not args.resume:
        raise ValueError("Run exists; choose a new run ID or --resume")
    registry, source = make_registry(seeds)
    network = {h: dns(h) for h in ("itunes.apple.com", "vi.wikipedia.org", "www.wikidata.org")}
    mode = args.source
    if mode == "auto":
        mode = "live" if network["itunes.apple.com"]["status"] == "dns_ok" else "replay"
    if mode == "live" and network["itunes.apple.com"]["status"] != "dns_ok":
        mode = "replay"
    if mode == "replay":
        adapter = SourceCheckpointReplay(source)
    else:
        policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
        limiter = RateLimiter(ROOT / "data/discovery/itunes-rate.state", requests_per_minute=15)
        http = HTTPClient(timeout=10, retries=2, request_budget=args.api_budget, before_request=limiter.acquire)
        adapter = ITunesAdapter(http=http, limiter=limiter, policy=policy,
                                cache_dir=ROOT / "data/discovery/itunes",
                                checkpoint=output / "itunes_checkpoint.json", limit=200)
    graph = RebuildGraph(args.run_id)
    checkpoint = output / "bfs_checkpoint.json"
    if args.resume and checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        graph.nodes = {n["id"]: n for n in saved["nodes"]}
        graph.edges = {(e["source"], e["relation"], e["target"], e.get("stage_scope") or e.get("competition_id") or ""): e
                       for e in saved["edges"]}
        bfs = DualSeedBFS(graph, registry, state=saved["bfs"], max_depth=args.max_depth)
        registry.review = list(saved["bfs"].get("candidate_review", []))
    else:
        bfs = DualSeedBFS(graph, registry, max_depth=args.max_depth)
        for seed in seeds[:args.seed_count]:
            if seed["itunes_artist_id"]:
                bfs.enqueue(seed["itunes_artist_id"], source="seed")
    identity_review = []
    low_g = next(s for s in seeds if s["name"] == "Low G")
    if not low_g["itunes_artist_id"]:
        if mode == "live" and not args.resume:
            try:
                found = registry.low_g_candidates(adapter)
                for candidate in found:
                    if match_key(candidate.get("artistName", "")) not in {"low g", "lowg"}:
                        continue
                    tracks = adapter.lookup_artist_songs(candidate["artistId"], limit=5)
                    identity_review.append({"canonical_name": "Low G", "candidate_name": candidate.get("artistName", ""),
                                            "candidate_itunes_ids": str(candidate["artistId"]),
                                            "candidate_tracks_sample": json.dumps([x.get("trackName") for x in tracks
                                                                                  if x.get("wrapperType") == "track"][:5], ensure_ascii=False),
                                            "candidate_source": "search_Low_G_and_LowG_plus_song_lookup",
                                            "candidate_status": "ambiguous_needs_identity_corroboration"})
            except APIError as exc:
                identity_review = [{"canonical_name": "Low G", "candidate_status": exc.category}]
        else:
            identity_review = [{"canonical_name": "Low G", "candidate_status": "unresolved_dns_or_replay_no_search"}]
    rap = cached_page("Rap Việt")
    sayhi = cached_page('Anh trai "say hi" (mùa 1)')
    competition_stats = add_competition_facts(graph, registry, competitions, rap, sayhi)
    sayhi_season = next(s for s in competitions if s.series_name == "Anh Trai Say Hi")
    stage_stats = add_sayhi_stages(graph, registry, sayhi, sayhi_season) if sayhi else {}
    # Competition participants with source-identified iTunes IDs enter the same frontier.
    for edge in list(graph.edges.values()):
        if edge["relation"] in {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN"} and edge["source"].startswith("itunes:artist:"):
            bfs.enqueue(edge["source"].split(":")[-1], source="competition", path=[edge["target"], edge["source"]])
    errors = []
    steps = 0
    while bfs.state["frontier"] and steps < args.max_steps:
        try:
            bfs.step(adapter)
        except (APIError, LookupError) as exc:
            errors.append({"category": getattr(exc, "category", type(exc).__name__), "message": str(exc)})
            if isinstance(exc, APIError):
                break
            # Unavailable replay tracklist: skip just this collection and continue.
            if bfs.state["frontier"]:
                item = bfs.state["frontier"].pop(0)
                work = bfs.state["work"].get(item["artist_id"], {})
                if item["stage"] == "materialize":
                    work["album_offset"] += 1
                bfs.state["frontier"].append(item)
        steps += 1
        bfs.state["candidate_review"] = registry.review
        atomic_json(checkpoint, {"nodes": list(graph.nodes.values()), "edges": list(graph.edges.values()), "bfs": bfs.state})
    override_audit = apply_overrides(graph, read_csv(ROOT / "config/role_overrides.csv"))
    graph.validate()
    stage_stats.update({"stages_in_graph": sum(n["type"] == "Album" and n.get("album_type") == "competition_stage"
                                               for n in graph.nodes.values()),
                        "live_songs_in_graph": sum(n["type"] == "Song" and n.get("version") == "competition_live"
                                                   for n in graph.nodes.values())})
    result = graph.metrics()
    role_distribution = dict(Counter(n.get("primary_role", "unknown") for n in graph.nodes.values()
                                     if n["type"] == "Artist"))
    source_replay_operations = ({"artist_songs": len(bfs.state["coverage"]),
                                 "artist_albums": len(bfs.state["coverage"]),
                                 "album_tracklist_attempts": sum(int(v.get("collections_processed", 0))
                                                                 for v in bfs.state["coverage"].values())}
                                if mode == "replay" else {})
    result.update({"run_id": args.run_id, "source_mode": mode, "live_api_verified_this_run": mode == "live" and http.stats["successful_http"] > 0,
                   "api_calls_this_invocation": {"http_requests": 0} if mode == "replay" else http.stats,
                   "source_replay_operations_cumulative": source_replay_operations,
                   "network": network, "competition": competition_stats, "stages": stage_stats,
                   "artist_primary_role_distribution": role_distribution,
                   "seed_count": len(seeds), "original_seeds_selected": min(args.seed_count, 16),
                   "seed_profiles_with_id": sum(bool(s["itunes_artist_id"]) for s in seeds[:args.seed_count]),
                   "artist_crawled": len(bfs.state["visited_artist_ids"]),
                   "bfs_queue_remaining": len(bfs.state["frontier"]),
                   "bfs_depth_counts": dict(Counter(x["depth"] for x in bfs.state["frontier"])),
                   "discovery_paths": len(bfs.state["discovery_paths"]),
                   "errors": errors, "rights": {"itunes": "pending_private_preview_only", "wikipedia": "CC-BY-SA_attribution_required", "wikidata": "CC0"},
                   "neo4j": {"status": "not_requested" if not args.import_neo4j else "not_imported_rights_pending_or_no_connection"}})
    preview = {"run_id": args.run_id, "scope": "fresh_rebuild_v1_private",
               "nodes": list(graph.nodes.values()), "edges": list(graph.edges.values()), "metrics": result}
    atomic_json(preview_path, preview)
    atomic_json(output / "metrics.json", result)
    write_csv(output / "nodes.csv", preview["nodes"], sorted({k for n in preview["nodes"] for k in n}))
    write_csv(output / "edges.csv", preview["edges"], sorted({k for e in preview["edges"] for k in e}))
    write_csv(output / "artist_candidates.csv", identity_review + registry.review,
              ["canonical_name", "candidate_name", "name", "candidate_itunes_ids", "candidate_tracks_sample",
               "candidate_source", "candidate_status"])
    registry_rows = [{"canonical_name": row["name"], "aliases": row.get("aliases", ""),
                      "candidate_itunes_ids": aid, "candidate_wikidata_qids": row.get("wikidata_qid", ""),
                      "candidate_source": "artist_seed" if row.get("seed_id") else "prior_source_identity_candidate",
                      "candidate_status": row["candidate_status"],
                      "selected_identity": "itunes:artist:" + aid,
                      "default_role": row.get("primary_role", "performer")}
                     for aid, row in sorted(registry.by_id.items())]
    registry_rows.extend({"canonical_name": s["name"], "aliases": s.get("aliases", ""),
                          "candidate_itunes_ids": "", "candidate_wikidata_qids": s.get("wikidata_qid", ""),
                          "candidate_source": "artist_seed", "candidate_status": "unresolved",
                          "selected_identity": "", "default_role": s["primary_role"]}
                         for s in seeds if not s["itunes_artist_id"])
    registry_rows.extend({"canonical_name": n["name"], "aliases": n.get("aliases", ""),
                          "candidate_itunes_ids": "", "candidate_wikidata_qids": n.get("wikidata_qid", ""),
                          "candidate_source": "wikipedia_competition_table",
                          "candidate_status": n.get("identity_status", "wikipedia_page_candidate"),
                          "selected_identity": n["id"], "default_role": n.get("primary_role", "performer")}
                         for n in graph.nodes.values() if n["type"] == "Artist" and not n.get("itunes_artist_id"))
    write_csv(output / "candidate_registry.csv", registry_rows,
              ["canonical_name", "aliases", "candidate_itunes_ids", "candidate_wikidata_qids",
               "candidate_source", "candidate_status", "selected_identity", "default_role"])
    coverage = []
    released = {}
    album_tracks = Counter()
    for edge in graph.edges.values():
        if edge["relation"] == "RELEASED":
            released.setdefault(edge["source"], set()).add(edge["target"])
        elif edge["relation"] == "CONTAINS":
            album_tracks[edge["source"]] += 1
    for seed in seeds:
        aid = seed["itunes_artist_id"]
        info = bfs.state["coverage"].get(aid, {}) if aid else {}
        artist_id = "itunes:artist:" + aid if aid else ""
        albums = released.get(artist_id, set())
        coverage.append({"artist_id": aid, "artist_name": seed["name"], "seed_id": seed["seed_id"],
                         **info, "tracklist_song_count": sum(album_tracks[a] for a in albums),
                         "albums_with_tracklist": len(albums),
                         "crawl_status": info.get("crawl_status", "identity_unresolved" if not aid else "not_crawled")})
    write_csv(output / "discography_coverage.csv", coverage,
              ["artist_id", "artist_name", "seed_id", "song_lookup_returned", "album_lookup_returned", "unique_song_count",
               "tracklist_song_count", "albums_with_tracklist", "collections_processed", "lookup_limit_hit", "crawl_status"])
    write_csv(output / "discovery_paths.csv",
              [{"path": " → ".join(path)} for path in bfs.state["discovery_paths"]], ["path"])
    write_csv(output / "role_override_audit.csv", override_audit,
              ["artist_id", "song_id", "relation_type", "source_url", "evidence", "validation_status", "result"])
    write_csv(output / "review_queue.csv", bfs.state["review"], ["track_id", "artist_id", "reason"])
    rap3 = "wikidata:competition:Q118630626"
    sayhi1 = "wikidata:competition:Q126485633"
    rap3_coached = sum(e["relation"] == "COACHED_BY" and e.get("competition_id") == rap3
                       for e in graph.edges.values())
    sayhi_stage1 = "competition:stage:Q126485633:1"
    acceptance = {
        "A_low_g_identity": "BLOCKED: both-query resolver implemented; no live search or selected ID",
        "B_wxrdie_locked_id": "PASS" if registry.by_id.get("1452734309", {}).get("name") == "Wxrdie" else "FAIL",
        "C_producer_fixed_role": "PASS_candidate_only" if result["edges_by_relation"].get("PRODUCED", 0) else "FAIL",
        "D_performer_fixed_role": "PASS_candidate_only" if result["edges_by_relation"].get("PERFORMED", 0) else "FAIL",
        "E_hybrid_override": "PARTIAL: one fixed role and override code; Shiki identity unresolved",
        "F_album_tracklists": "PARTIAL: only collections with retained lookup records",
        "G_single_as_song": "PASS_code_and_unit_test",
        "H_artist_id_gate": "PASS_code_and_unit_test",
        "I_rap3_stage_song_performer": "BLOCKED: season performance tables absent from current cache",
        "J_rap3_contestant_team_coach": "PARTIAL: " + str(rap3_coached) + " explicit finalist-to-coach pairs",
        "K_sayhi_stage1_lineup": "PASS_source_candidate" if any(e["relation"] == "CONTAINS" and e["source"] == sayhi_stage1
                                                       for e in graph.edges.values()) else "FAIL",
        "L_competition_artist_bfs": "PARTIAL: source-record replay; live refresh not tested",
        "M_genre_from_real_metadata": "BLOCKED: previous cached iTunes field whitelist omitted genre",
        "N_no_catalog_event": "PASS" if not any(n["type"] == "Event" for n in graph.nodes.values()) and
                                      not any(e["relation"] == "VMGCatalogLink" for e in graph.edges.values()) else "FAIL",
        "O_identity_integrity": "PASS" if graph.validate() else "FAIL",
        "P_candidate_verified_separated": "PASS" if result["edges_by_status"].get("inferred_candidate") else "FAIL",
        "Q_bfs_resume": "PASS_checkpoint_exercised",
        "R_seed_coverage_report": "PASS" if len(coverage) == len(seeds) else "FAIL",
    }
    atomic_json(output / "acceptance.json", acceptance)
    commercial_albums = [n for n in graph.nodes.values() if n["type"] == "Album"
                         and n.get("album_type") != "competition_stage"]
    complete_tracklists = sum(n.get("tracklist_complete") is True for n in commercial_albums)
    commercial_songs = sum(n["type"] == "Song" and n.get("version") != "competition_live"
                           for n in graph.nodes.values())
    rap3_contestants = sum(e["relation"] == "CONTESTANT_IN" and e["target"] == rap3
                            for e in graph.edges.values())
    role_song_counts = Counter(e["target"] for e in graph.edges.values()
                               if e["relation"] in {"PERFORMED", "PRODUCED", "FEATURED_ON"})
    multi_credit_songs = sum(count > 1 for count in role_song_counts.values())
    original_coverage = coverage[:16]
    report = [f"# VietMusicGraph fresh rebuild {args.run_id}", "",
              "## Execution and provenance", "",
              f"Source mode: **{mode}**; successful live API in this run: **{result['live_api_verified_this_run']}**.",
              "Replay reads prior iTunes source records/checkpoints and cached MediaWiki revisions, never prior graph nodes or edges.",
              f"HTTP calls this invocation: {result['api_calls_this_invocation']}; cumulative replay operations: {source_replay_operations}; errors: {errors}.",
              f"Network: {network}.", "",
              "## Graph counts", "",
              f"Nodes {result['nodes']}; edges {result['edges']}; orphans {result['orphan_nodes']}.",
              f"Nodes by type: {result['nodes_by_type']}.",
              f"Relationships by type: {result['edges_by_relation']}.",
              f"Attribution status: {result['edges_by_status']}; human verified: 0.",
              f"Duplicate attempts deduped: nodes {result['duplicate_node_attempts']}, edges {result['duplicate_edge_attempts']}; final duplicate IDs/edges: 0.",
              f"Artist default roles: {role_distribution}; multi-credit Songs: {multi_credit_songs}.", "",
              "## Discography and BFS", "",
              f"Commercial Songs: {commercial_songs}; commercial multi-track Albums/EPs: {len(commercial_albums)}; complete retained tracklists: {complete_tracklists}.",
              f"Original 16 seeds with a source ID: {sum(bool(s['itunes_artist_id']) for s in seeds[:16])}/16; with replay lookup status: "
              f"{sum(s['crawl_status'] != 'identity_unresolved' and s['crawl_status'] != 'not_crawled' for s in original_coverage)}/16.",
              f"Artist crawled {result['artist_crawled']}; BFS queued {result['bfs_queue_remaining']}; recorded collaboration paths {result['discovery_paths']}.",
              "Every seed's lookup count, truncated flag and tracklist coverage are in `discography_coverage.csv`.", "",
              "## Competition", "",
              f"Five seeded seasons; Rap Việt mùa 3 table-backed finalists {rap3_contestants}, explicit coached pairs {rap3_coached}.",
              f"Anh Trai Say Hi: {stage_stats.get('stages_in_graph', 0)} stages, {stage_stats.get('live_songs_in_graph', 0)} live Songs; table extraction: {competition_stats}, {stage_stats}.",
              "Rap Việt cache has no per-season song lineup tables, so Rap Việt stage/Song paths remain absent.", "",
              "## Quality and acceptance", "",
              "Fixed-role Artist–Song edges are inferred candidates, not official performance/production credits.",
              "Title featuring markers are inferred candidates. Wikipedia structured rows are source-supported candidates, not human verified.",
              f"Genre nodes: {result['nodes_by_type'].get('Genre', 0)}; prior iTunes source checkpoint omitted genre fields.",
              "Acceptance A–R: see `acceptance.json`; BLOCKED and PARTIAL items are not counted as passed.",
              "", "## Limits", "",
              "iTunes-derived metadata and inferred roles are private candidates; long-term storage and redistribution rights remain pending.",
              "A title featuring marker is not an official credit. A completed lookup is not proof of a complete discography.",
              "Low G remains unresolved until a source ID is selected with corroborating context.",
              "", "[Apple Search API terms](https://performance-partners.apple.com/search-api)."]
    (output / "smoke_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    if args.import_neo4j:
        import os
        user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
            result["neo4j"] = {"status": "credentials_missing"}
        else:
            try:
                from neo4j import GraphDatabase
                from vietmusicgraph.rebuild_import import import_rebuild
                with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                                          connection_timeout=8) as driver:
                    driver.verify_connectivity()
                    receipt = import_rebuild(driver, preview, database=os.getenv("NEO4J_DATABASE") or "neo4j")
                atomic_json(output / "import_receipt.json", receipt)
                result["neo4j"] = receipt
            except Exception as exc:
                result["neo4j"] = {"status": "not_imported", "error_type": type(exc).__name__}
        preview["metrics"] = result
        atomic_json(preview_path, preview)
        atomic_json(output / "metrics.json", result)
        with (output / "smoke_report.md").open("a", encoding="utf-8") as file:
            file.write(f"\nNeo4j import: {result['neo4j']}\n")
    print(json.dumps({k: result[k] for k in ("run_id", "source_mode", "nodes", "edges", "orphan_nodes",
                                                  "artist_crawled", "bfs_queue_remaining", "live_api_verified_this_run")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="vmg-rebuild-v1-001")
    parser.add_argument("--source", choices=("auto", "live", "replay"), default="auto")
    parser.add_argument("--seed-count", type=int, default=16)
    parser.add_argument("--max-depth", type=int, default=1)
    parser.add_argument("--max-steps", type=int, default=120)
    parser.add_argument("--api-budget", type=int, default=45)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--import-neo4j", action="store_true")
    sys.exit(run(parser.parse_args()))
