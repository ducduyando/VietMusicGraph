"""Live bounded pilot: custom seeds + Wikipedia/Wikidata + licensed Apple usage."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import yaml

from .apple_music import AppleMusicAdapter
from .catalog_graph import ingest_apple_catalog
from .evaluation import create_review, evaluate_review
from .experimental_diagnostics import check_network
from .graph import export_graph, import_graph, read_csv, write_csv
from .http import APIError, HTTPClient
from .metrics import calculate_metrics
from .models import Graph, NODE_TYPES, SCHEMA
from .resolution import assess_match, load_pilot_identities
from .usage import UsagePolicy
from .validation import validate_experimental_evidence
from .wiki_adapter import WikipediaWikidataAdapter

log = logging.getLogger(__name__)


def save_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def source_coverage(graph):
    result = {}
    for source in ["custom", "wikidata", "wikipedia", "apple_music"]:
        nodes = [n for n in graph.nodes.values() if n.source_system == source]
        edges = [e for e in graph.edges.values() if e.source_system == source]
        evidence_edges = [e for e in graph.edges.values() if any(p.get("source_system") == source for p in e.provenance)]
        result[source] = {"nodes_by_type": {t: sum(n.node_type == t for n in nodes) for t in NODE_TYPES},
                          "edges_by_relation": {r: sum(e.relation == r for e in edges) for r in SCHEMA},
                          "primary_nodes": len(nodes), "primary_edges": len(edges), "edges_with_source_evidence": len(evidence_edges)}
    return result


def matching_evaluation(directory):
    rows = read_csv(Path(directory) / "matching_review.csv")
    counts = {"correct": 0, "incorrect": 0, "uncertain": 0, "unreviewed": 0}
    for row in rows:
        label = row["label"].strip()
        if label and label not in {"correct", "incorrect", "uncertain"}:
            raise ValueError("Invalid matching review label")
        if label and (not row["reviewer"].strip() or not row["reviewed_at"].strip() or not row["verified_source_ids"].strip()):
            raise ValueError("Matching labels require selected source IDs, reviewer and review time")
        counts[label or "unreviewed"] += 1
    reviewed = sum(counts[k] for k in ["correct", "incorrect", "uncertain"])
    return {"accuracy": counts["correct"] / reviewed if reviewed else None, "reviewed": reviewed,
            "total_seeds": len(rows), **counts, "uncertain_counts_as_correct": False}


def pilot_decision(metrics, network, rights, settings):
    external_edges = sum(c["primary_edges"] for s, c in metrics["coverage_by_source"].items() if s != "custom")
    if not external_edges:
        return "STOP"
    matching, precision = metrics["artist_matching"], metrics["manual_precision"]
    goal = settings["pilot"]
    ready = (matching["accuracy"] is not None and matching["accuracy"] >= goal["min_matching_accuracy"]
             and metrics["verified_seed_matches"] >= goal["min_verified_seed_matches"] and precision["passed"]
             and metrics["unique_song_count"] >= goal["min_real_songs"] and metrics["active_relation_types"] >= goal["min_real_relation_types"])
    apple = network.get("apple_probe", {})
    if ready and apple.get("status") == "authenticated_storefront_probe_passed" and rights.permitted("apple_music", "kg_storage"):
        return "GO"
    return "CONDITIONAL GO"  # Continue only the permitted, bounded pilot; never means scale.


def report_pilot(output, metrics, network, rights, status, settings):
    matching = metrics["artist_matching"]
    table = "\n".join(f"| {s} | {c['primary_nodes']} | {c['primary_edges']} |" for s, c in metrics["coverage_by_source"].items())
    relations = "\n".join(f"| {r} | {metrics['edges_per_relation'][r]} |" for r in SCHEMA)
    hosts = "\n".join(f"| {r['host']} | {r['dns']} | {r['tls']} | {r['http_status']} | {r['status']} |" for r in network["targets"].values())
    doc = f"""# VietMusicGraph — Wikipedia/Wikidata + Apple Music pilot

## Decision: {metrics['decision']}

Run `{metrics['run_id']}` · actual live execution · {network['observed_at']}.
No Spotify or MusicBrainz adapter was called. No catalog fixture was substituted.
Full-scale crawl: **disabled**. GO, if ever obtained, applies only to this bounded pilot;
it does not establish the 2,000-node/5,000-edge targets or a 10-relation production graph.

## Results actually obtained

- Seeds: {metrics['seed_count']} (the original 16 plus Gió and tlinh).
- Priority: Wxrdie, Gió, MCK, tlinh. Gió requires manual disambiguation.
- Graph nodes: {metrics['total_nodes']}; original edges: {metrics['total_edges']}.
- User-supplied seed-only nodes: {metrics['seed_only_nodes']}. These are **not source-verified artists** and do not count toward a successful live crawl.
- Verified seed source mappings: {metrics['verified_seed_matches']}.
- Artist matching accuracy: {matching['accuracy'] if matching['accuracy'] is not None else 'NOT MEASURED'}; reviewed {matching['reviewed']}/{matching['total_seeds']}.
- Unique graph Song/Album: {metrics['unique_song_count']}/{metrics['nodes_per_type']['Album']}.
- Active relation types: {metrics['active_relation_types']}/12; edge manual review: {metrics['manual_precision']['status']}.
- Apple developer token present: {network['apple_developer_token_present']}; authenticated diagnostic: {network['apple_probe']['status']}.
- Apple catalog/coverage: {status['apple_catalog']}; catalog counts are null when not measured, not a claim of no songs/albums on Apple Music.
- Neo4j: {status['neo4j']['status']}. No source rights are inferred from API reachability.

| Primary source | Nodes | Original edges |
|---|---:|---:|
{table}

`metrics.json` reports all 6 node types and 12 relation types for every source,
including evidence-source overlap separately. Multiple citations never add facts.

## Independent network observations

| Host | OS DNS | TLS | HTTP | Status |
|---|---|---|---|---|
{hosts}

The independent probes send no developer token. An HTTP 401 there can mean the
endpoint requires authentication. A resolver/proxy/TLS/timeout error does not establish
credential validity. HTTP 403 and 429 are distinct observations. Proxy addresses,
tokens and response bodies are not written to reports. Root cause can remain unknown.

## Rights and persistence boundary

Apple policy review: [Apple Developer Program License Agreement, 3.3.6(D)](https://developer.apple.com/support/terms/apple-developer-program-license-agreement/).
Its MusicKit purpose and content restrictions do not establish permission for this
standalone research KG. In-memory use is not automatically exempt. Current permissions:
catalog experiment `{rights.permitted('apple_music', 'catalog_memory')}`;
Apple KG storage/import `{rights.permitted('apple_music', 'kg_storage')}`.
An applicable grant/scope/reviewer is required before the policy module allows these
purposes. A token or a configuration status toggle alone is insufficient.

No Apple catalog payload, artwork, preview, artist/album/song name or unapproved
catalog-derived edge is written. `catalog_coverage.csv` contains seed inputs and
diagnostic states; unmeasured catalog values stay empty. Apple candidates are kept
in process memory only, unless permission explicitly covers persistence. Wikidata
uses CC0 with statement revisions/references. Wikipedia retains revision links,
attribution/license basis. Custom seeds are user assertions with stored internal IDs.

## Evidence and resolution

An exact name or alias match is a candidate, never an automatic merge. Reviewed source
IDs and corroborating official URLs take priority. Names such as Gió remain ambiguous
until a human reviews the mapping; no invented QID/page ID/Apple artist ID is assigned.
`identity_mappings.csv` accepts entities without a Wikipedia/Wikidata identifier.
Artist, Collective, Competition and Event types are explicit in reviewed mappings;
the parser does not infer them from names.

Edges include URL, system, source record, evidence, confidence rubric score,
validation status, storage rights and provenance records. Rule acceptance does not
claim human validation. Musical work is not a seventh node: Song means a verified
recording. composerName, matching titles, co-credits, band membership and album-level
producer credits do not establish recording-specific performer/featured/producer/writer roles.
Work-only credits are not assigned to recordings. Competition season and event
edition identities must be explicit. Scheduled lineup alone does not establish a
completed performance; review source temporal context before acceptance.

## Failure reasons and acceptance gates

Detailed per-seed outcomes and errors: `catalog_coverage.csv`, `identity_candidates.json`,
`adapter_status.json`, `matching_review.csv`, `environment.json`. Unavailable sources
remain unmeasured; no result is labelled "not found" because of a network error.

Pilot acceptance requires at least {settings['pilot']['min_verified_seed_matches']} independently reviewed seed mappings,
matching accuracy ≥{settings['pilot']['min_matching_accuracy']:.0%}, at least {settings['pilot']['min_real_songs']} real permitted recordings,
{settings['pilot']['min_real_relation_types']} evidenced relation types and ≥37/40 correct manually reviewed real edges.
Uncertain is not correct. These are operational gates, not statistical proof of
population precision. Import twice into the same run must preserve counts and
provenance. License/source reachability must hold for each imported record.

No full crawler is enabled. Before scale, establish whether 10 real relation types
and the target size are supported by unique source facts; report shortfalls without
padding nodes or duplicating edges. Current remaining blockers are recorded in
`adapter_status.json`; no successful live API/Neo4j test is claimed without evidence.
"""
    (Path(output) / "smoke_report.md").write_text(doc, encoding="utf-8")


def run_pilot(root, *, run_id="apple-wiki-pilot-001", seed_file=None, do_import=True):
    root = Path(root)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", run_id):
        raise ValueError("Invalid run ID")
    settings = yaml.safe_load((root / "config/experimental.yaml").read_text())
    rights = UsagePolicy.load(root / "config/source_rights.yaml")
    seeds, registry = load_pilot_identities(seed_file or root / "config/pilot_seeds.csv", root / "config/identity_mappings.csv", rights)
    if not seeds:
        raise ValueError("At least one seed is required")
    for node in registry.nodes.values():
        for source in node.properties.get("source_ids", {}):
            rights.require(source, "kg_storage")
    if len(seeds) > settings["limits"]["max_seeds"]:
        raise ValueError("Pilot seed budget exceeded; no full crawl")
    priority = {name: i for i, name in enumerate(settings["priority_seeds"])}
    seeds.sort(key=lambda s: priority.get(s["name"], len(priority)))
    output = root / "data/runs" / run_id
    output.mkdir(parents=True, exist_ok=False)
    save_json(output / "run_manifest.json", {"run_id": run_id, "pipeline": "wikipedia_wikidata_apple", "mode": "live",
              "created_at": datetime.now(timezone.utc).isoformat(), "full_scale_enabled": False})
    user_agent = os.getenv("WIKIPEDIA_USER_AGENT", "VietMusicGraph/0.2 (local bounded pilot)")
    net = check_network(timeout=settings["network"]["timeout"], user_agent=user_agent)
    http_options = {**settings["network"], "request_budget": settings["limits"]["requests_per_source"]}
    apple = AppleMusicAdapter(http=HTTPClient(**http_options), policy=rights, max_requests=settings["limits"]["requests_per_source"])
    net["apple_probe"] = apple.probe() if net["targets"]["apple_music"]["http_status"] in {200, 401, 403} else {
        "status": "not_attempted_network_failure", "token_status": "present" if apple.token else "missing_developer_token"}
    wiki = WikipediaWikidataAdapter(http=HTTPClient(**http_options), user_agent=user_agent,
                                    cache_dir=root / "data/raw/wikipedia", max_requests=settings["limits"]["requests_per_source"])
    graph = Graph()
    for node in registry.nodes.values():
        graph.add_node(node)
    status = {"pipeline": "wikipedia_wikidata_apple", "apple_catalog": "not_attempted_pending_usage_rights" if not rights.permitted("apple_music", "catalog_memory") else "not_attempted",
              "errors": [], "wikipedia_pages": [], "wikidata_statements": [], "neo4j": {"status": "not_attempted"}}
    ready = {s: net["targets"][s]["http_status"] == 200 for s in ["wikipedia", "wikidata"]}
    apple_ready = net["apple_probe"]["status"] == "authenticated_storefront_probe_passed" and rights.permitted("apple_music", "catalog_memory")
    candidates, coverage, matching = [], [], []
    sampled_song_ids = set()
    for seed in seeds:
        node = registry.by_external("custom", seed["seed_id"])
        row = {"seed_id": seed["seed_id"], "artist": seed["name"], "entity_id": node.id,
               "wikidata_status": "not_tested_network", "wikipedia_status": "not_tested_network",
               "apple_status": status["apple_catalog"], "apple_candidate_count": "", "sampled_albums": "", "sampled_songs": "",
               "coverage_complete": False, "identity_status": node.properties["verification_status"]}
        for source in ["wikidata", "wikipedia"]:
            if not ready[source]:
                continue
            try:
                found = wiki.search_identities(seed["name"], max_items=settings["limits"]["search_candidates"]) if source == "wikidata" else wiki.wikipedia_candidates(seed.get("wikipedia_title") or seed["name"])
                candidates.append({"seed_id": seed["seed_id"], "source": source, "candidates": found,
                                   "match_assessment": [assess_match(seed, c, node, source) for c in found]})
                row[source + "_status"] = "candidates_need_review" if found else "no_candidates_in_bounded_query"
            except APIError as exc:
                row[source + "_status"] = exc.category
                ready[source] = False
                status["errors"].append({"seed_id": seed["seed_id"], "source": source, "category": exc.category})
        if apple_ready:
            try:
                found = list(apple.search_artists(seed["name"], max_items=settings["limits"]["search_candidates"]))
                row["apple_status"] = "candidates_memory_only"
                selected = registry.catalog_matches.get(node.id) or node.properties.get("source_ids", {}).get("apple_music")
                remaining = settings["limits"]["total_catalog_songs"] - len(sampled_song_ids)
                if selected and remaining > 0:
                    albums = list(apple.artist_catalog(selected, max_items=settings["limits"]["albums_per_artist"]))
                    tracks = {}
                    for album in albums:
                        remaining = settings["limits"]["total_catalog_songs"] - len(sampled_song_ids)
                        if remaining <= 0:
                            break
                        tracks[album["id"]] = list(apple.album_tracklist(album["id"], max_items=min(remaining, settings["limits"]["tracks_per_album"])))
                        sampled_song_ids.update(t["id"] for t in tracks[album["id"]] if t["type"] == "songs")
                    if rights.permitted("apple_music", "kg_storage"):
                        ingest_apple_catalog(albums, tracks, registry, graph, rights)
                    if rights.permitted("apple_music", "diagnostic_metrics"):
                        row.update(apple_candidate_count=len(found), sampled_albums=len(albums),
                                   sampled_songs=len({t["id"] for ts in tracks.values() for t in ts if t["type"] == "songs"}))
                status["apple_catalog"] = "bounded_catalog_attempted; no_unapproved_persistence"
                # found/albums/tracks are never written without explicit purpose rights.
            except APIError as exc:
                row["apple_status"] = exc.category
                apple_ready = False
                status["errors"].append({"seed_id": seed["seed_id"], "source": "apple_music", "category": exc.category})
        coverage.append(row)
        matching.append({"seed_id": seed["seed_id"], "entity_id": node.id, "name": seed["name"], "verified_source_ids": "",
                         "label": "", "reviewer": "", "reviewed_at": "", "notes": "Gió requires manual verification" if node.properties["ambiguous"] else ""})
    # Fetch only reviewed entity identities; search results never become graph facts.
    for node in list(registry.nodes.values()):
        qid = node.properties.get("source_ids", {}).get("wikidata")
        if qid and ready["wikidata"]:
            try:
                entity = wiki.entity(qid)
                status["wikidata_statements"].append({"qid": qid, **wiki.extract_statements(entity, registry, graph, rights)})
            except APIError as exc:
                ready["wikidata"] = False
                status["errors"].append({"source": "wikidata", "category": exc.category})
        title = node.properties.get("wikipedia_title")
        if title and ready["wikipedia"] and len(status["wikipedia_pages"]) < settings["limits"]["wiki_pages"]:
            try:
                page = wiki.wikipedia_page(title)
                status["wikipedia_pages"].append({"pageid": page.pageid, "revision": page.revid, **wiki.extract_page(page, registry, graph, rights)})
            except APIError as exc:
                ready["wikipedia"] = False
                status["errors"].append({"source": "wikipedia", "category": exc.category})
    validate_experimental_evidence(graph, rights)
    export_graph(graph, output)
    save_json(output / "identity_candidates.json", candidates)
    write_csv(output / "catalog_coverage.csv", coverage, list(coverage[0]))
    write_csv(output / "matching_review.csv", matching, list(matching[0]))
    write_csv(output / "identity_mapping.csv", registry.export_rows(), ["entity_id", "source_system", "source_id"])
    create_review(graph, output, run_id)
    metrics = calculate_metrics(graph)
    metrics.pop("percentage_spotify_tracks_with_multiple_artist_credits", None)
    for key in list(metrics["missing_credit_statistics"]):
        if key.startswith("spotify_"):
            del metrics["missing_credit_statistics"][key]
    metrics["missing_credit_statistics"]["apple_role_credits"] = "not_established_live; text/name co-credits never inferred as roles"
    metrics.update(run_id=run_id, pipeline="wikipedia_wikidata_apple", seed_count=len(seeds), full_scale_enabled=False,
                   seed_only_nodes=sum(n.properties.get("verification_status") == "seed_only" for n in graph.nodes.values()),
                   verified_seed_matches=sum(registry.nodes[s["entity_id"]].properties["verification_status"] == "human_verified" for s in seeds),
                   artist_matching=matching_evaluation(output), manual_precision=evaluate_review(graph, output), coverage_by_source=source_coverage(graph))
    metrics["decision"] = pilot_decision(metrics, net, rights, settings)
    metrics["live_smoke_passed"] = metrics["decision"] == "GO"
    if graph.edges and do_import and all(os.getenv(k) for k in ["NEO4J_URI", "NEO4J_PASSWORD"]) and (os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")):
        try:
            from neo4j import GraphDatabase
            with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER"), os.environ["NEO4J_PASSWORD"]), connection_timeout=8) as driver:
                driver.verify_connectivity()
                status["neo4j"] = import_graph(driver, graph, run_id=run_id, database=os.getenv("NEO4J_DATABASE", "neo4j"))
        except Exception as exc:
            status["neo4j"]["status"] = "failed_" + type(exc).__name__
    else:
        status["neo4j"]["status"] = "not_imported_no_evidenced_edges" if not graph.edges else "not_imported_credentials_missing"
    save_json(output / "metrics.json", metrics)
    save_json(output / "environment.json", net)
    save_json(output / "adapter_status.json", status)
    save_json(output / "usage_rights.json", rights.describe())
    report_pilot(output, metrics, net, rights, status, settings)
    save_json(output / "artifact_hashes.json", {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.iterdir()) if p.name != "artifact_hashes.json"})
    log.info("Experimental pilot artifacts written: %s; %s", output, metrics["decision"])
    return output, metrics
