"""Current bounded source pipeline. Candidate discovery never equals KG facts."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import yaml

from .evaluation import create_review, evaluate_review
from .graph import export_graph, import_graph, load_graph, read_csv, write_csv
from .http import APIError, HTTPClient
from .itunes import ITunesAdapter, RateLimiter
from .itunes_graph import ingest_collection
from .catalog_preview import CatalogPreview
from .metrics import calculate_metrics
from .models import Graph, NODE_TYPES, SCHEMA
from .relationship_support import support_matrix
from .resolution import assess_match, load_pilot_identities, rank_itunes_candidates, source_ids_for, select_itunes_profiles
from .source_diagnostics import check_network
from .usage import UsageBlocked, UsagePolicy
from .validation import validate_verified_kg as validate_experimental_evidence
from .wiki_adapter import WikipediaWikidataAdapter

PIPELINE = "itunes_wikipedia_wikidata"


def save_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def hashes(output):
    save_json(output / "artifact_hashes.json", {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.iterdir())
                                               if p.is_file() and p.name != "artifact_hashes.json"})


def configuration(root):
    return yaml.safe_load((Path(root) / "config/itunes_pilot.yaml").read_text()), UsagePolicy.load(Path(root) / "config/source_rights.yaml")


def diagnose(root):
    cfg, _ = configuration(root)
    limiter = RateLimiter(Path(root) / "data/discovery/itunes-rate.state", requests_per_minute=cfg["requests_per_minute"])
    return check_network(timeout=cfg["timeout"], user_agent=os.getenv("WIKIPEDIA_USER_AGENT", "VietMusicGraph/0.3 (local source pilot)"), itunes_limiter=limiter)


def coverage_by_source(graph):
    result = {}
    for source in ["itunes", "wikidata", "wikipedia", "custom"]:
        nodes = [n for n in graph.nodes.values() if n.source_system == source]
        edges = [e for e in graph.edges.values() if e.source_system == source]
        result[source] = {"nodes": {t: sum(n.node_type == t for n in nodes) for t in NODE_TYPES},
                          "edges": {r: sum(e.relation == r for e in edges) for r in SCHEMA},
                          "evidenced_edges": sum(any(p.get("source_system") == source for p in e.provenance) for e in graph.edges.values())}
    return result


def matching_metrics(output):
    rows = read_csv(output / "matching_review.csv")
    expected = json.loads((output / "matching_manifest.json").read_text())
    if len(rows) != len(expected) or {r["local_id"] for r in rows} != set(expected):
        raise ValueError("Matching sample changed or duplicated")
    reviewed = []
    for row in rows:
        fingerprint = hashlib.sha256(json.dumps([row["local_id"], row["entity_id"], row["name"]], ensure_ascii=False).encode()).hexdigest()
        if expected[row["local_id"]] != fingerprint:
            raise ValueError("Matching review identity changed")
        if not row["label"]:
            continue
        if row["label"] not in {"correct", "incorrect", "uncertain"} or not row["reviewer"] or not row["reviewed_at"] or not row["evidence_reference"]:
            raise ValueError("Invalid matching review; human reviewer/time required")
        reviewed.append(row)
    return {"reviewed": len(reviewed), "total": len(rows), "accuracy": sum(r["label"] == "correct" for r in reviewed) / len(reviewed) if reviewed else None,
            "uncertain_counts_as_correct": False}


def build_metrics(graph, output, manifest, summaries):
    metrics = calculate_metrics(graph)
    metrics.pop("percentage_spotify_tracks_with_multiple_artist_credits", None)
    for key in list(metrics["missing_credit_statistics"]):
        if key.startswith("spotify_"):
            del metrics["missing_credit_statistics"][key]
    metrics["missing_credit_statistics"]["itunes_roles"] = "not supplied as verified composer/producer/featured identities; no inference from names"
    successes = sum(r["itunes_status"] == "discovery_completed" for r in summaries)
    matched = sum(r["verified_match_observed"] in {True, "True"} for r in summaries)
    metrics.update(run_id=manifest["run_id"], pipeline=PIPELINE, pilot_seed_count=len(summaries),
                   observed_discovery_seed_count=successes, verified_live_artist_matches=matched,
                   artist_match_rate=matched / len(summaries) if successes else None,
                   artist_matching_accuracy=matching_metrics(output), manual_precision=evaluate_review(graph, output),
                   source_coverage=coverage_by_source(graph), unresolved_identities=sum(r["identity_status"] != "human_verified" for r in summaries),
                   duplicate_fact_candidate_rate=graph.duplicate_edges / graph.edge_attempts if graph.edge_attempts else None,
                   evidence_availability=sum(bool(e.provenance) for e in graph.edges.values()) / len(graph.edges) if graph.edges else None,
                   fixture_records_used=False, full_crawl_enabled=False)
    preview_file = output / "catalog_preview_counts.json"
    metrics["catalog_preview"] = json.loads(preview_file.read_text()) if preview_file.exists() else None
    metrics["selected_live_profile_seed_count"] = sum(int(r.get("selected_profiles_observed") or r.get("verified_profiles_observed") or 0) > 0 for r in summaries)
    metrics["unresolved_identities"] = sum(not (r["identity_status"] == "human_verified" or r.get("verified_match_observed") in {True, "True"}) for r in summaries)
    return metrics


def decide(metrics, cfg, rights):
    if not metrics["total_edges"] or not metrics["total_nodes"]:
        return "STOP"
    match = metrics["artist_matching_accuracy"]
    good = (metrics["manual_precision"]["passed"] and match["accuracy"] is not None and match["accuracy"] >= cfg["min_match_accuracy"]
            and metrics["verified_live_artist_matches"] >= cfg["min_verified_matches"] and metrics["unique_song_count"] >= cfg["min_songs"]
            and metrics["active_relation_types"] >= cfg["min_relation_types"])
    return "GO" if good and rights.permitted("itunes", "kg_storage") else "CONDITIONAL GO"


def render_report(output, metrics, network, rights, status):
    selected_names = ", ".join(r["name"] for r in read_csv(output / "discovery_summary.csv")[:4])
    preview = metrics.get("catalog_preview")
    preview_text = (f"Catalog diagnostic resources: **{preview['total_catalog_resources']}**; relation candidates: **{preview['total_relation_candidates']}**. "
                    f"Types: {preview['resource_counts_by_type']}. These are in-memory catalog counts; they are not verified KG facts or proof of matching accuracy."
                    if preview else "Catalog preview counts were not recorded by this older run. Do not substitute zeros or call it a failed discovery.")
    host_rows = "\n".join(f"|{r['host']}|{r['dns']}|{r['tls']}|{r['http_status']}|{r['status']}|" for r in network["targets"].values())
    nodes = "\n".join(f"|{kind}|{count}|" for kind, count in metrics["nodes_per_type"].items())
    relations = "\n".join(f"|{row['relation']}|{row['support']}|{row['accepted_live_edges']}|" for row in support_matrix(load_graph(output)))
    report = f"""# VietMusicGraph — iTunes Search API + Wikipedia/Wikidata

## Decision: {metrics['decision']}

Run `{metrics['run_id']}`. Recorded {network['observed_at']}.
Current pipeline calls **no Spotify, Apple Music Developer API, or MusicBrainz endpoint**.
It requires no iTunes credentials. Full-scale crawl has not run and remains disabled.

## Measured outcomes

### Catalog discovery preview

{preview_text}

### Verified KG

- Pilot selected {metrics['pilot_seed_count']} seeds by priority. First four: {selected_names}. Other configured seeds remain retained; only the configured pilot slice is crawled.
- Successful iTunes discovery seeds: {metrics['observed_discovery_seed_count']}/{metrics['pilot_seed_count']}.
- Verified artist matches observed in live responses: {metrics['verified_live_artist_matches']}; match rate: {metrics['artist_match_rate']}.
- Artist matching accuracy: {metrics['artist_matching_accuracy']['accuracy']} with {metrics['artist_matching_accuracy']['reviewed']} human reviews. None means not measured, not zero accuracy.
- Song/Album KG counts: {metrics['unique_song_count']}/{metrics['nodes_per_type']['Album']}. Discovery candidate counts are separate in `discovery_summary.csv`.
- Accepted original edges: {metrics['total_edges']}; active relationship types: {metrics['active_relation_types']}/12.
- Unresolved seed identities: {metrics['unresolved_identities']}.
- Exported duplicate nodes/edges: {metrics['exported_duplicate_nodes']}/{metrics['exported_duplicate_edges']}. Duplicate candidate ratio: {metrics['duplicate_fact_candidate_rate']}.
- Evidence availability among accepted edges: {metrics['evidence_availability']}.
- Manual sample: {metrics['manual_precision']['sample_size']}/40; review gate: {metrics['manual_precision']['status']}; precision: {metrics['manual_precision']['precision']}.
- Neo4j import: {status['neo4j']['status']}.

**Zero graph facts or header-only CSVs are a failed/blocked pilot, never a successful crawl.**
This is a blocked verified-KG outcome, not a claim that catalog discovery returned
no data. The iTunes storage gate is currently `{rights.permitted('itunes', 'kg_storage')}`.
When closed, source records and relation candidates do not call the KG materializer,
even for a reviewed profile. Selecting a first-result profile enables bounded lookup
but does not automatically grant persistence or mark human validation complete.
User-supplied seed candidates do not appear in the verified KG until explicitly reviewed.
No fixture content was inserted into the live run. Coverage unknown because of network
failure is not evidence that an artist/song/album is absent from a source.

|Node type|Accepted nodes|
|---|---:|
{nodes}

|Relationship|Parser capability|Accepted live edges|
|---|---|---:|
{relations}

See `relationship_coverage.csv` for the source fields, direction and acceptance rule
for all twelve relations. Examples MEMBER_OF and PARTICIPATED_IN map to the existing
AFFILIATED_WITH and CONTESTANT_IN. No new relationship names are introduced.

## Network diagnostics

|Host|OS DNS|TLS|HTTP|Observation|
|---|---|---|---|---|
{host_rows}

DNS, TLS, proxy errors, timeout, 401, 403, 429 and server errors have separate statuses.
No HTTP response means credentials/permissions have not been assessed. The public
iTunes endpoints require no token, so transport failure is not a credentials verdict.
An OS DNS failure can coexist with a functioning proxy; it does not alone determine
the external root cause. Queries are sequential, rate-limited to at most 15/minute,
including retry attempts; a shared local state limits repeated CLI invocations too.

## Storage and rights

[Apple iTunes Search API documentation](https://performance-partners.apple.com/search-api)
describes public discovery/lookup and recommends caching. It does not establish an
open-data license for this persistent research KG. iTunes KG storage/import permission:
**{rights.permitted('itunes', 'kg_storage')}**. This review is scoped to iTunes, not to the
different MusicKit developer API. No promotional audio, artwork, preview URL or artwork
URL is downloaded, cached or exported. Response JSON is filtered through a whitelist.

Discovery records are kept only in a one-hour temporary cache under `data/discovery/itunes`;
every CLI access purges expired files. There is no background cleanup daemon. Source
payloads are not copied into permanent run CSVs. Checkpoints hold query signatures,
statuses and diagnostic counts. Resume reuses a cache only while valid; otherwise it
re-fetches at the source rate. User must purge expired caches before archival/sharing.

Verified KG facts, discovery receipts, provenance and review queues are separate.
Only source-licensed/permission-reviewed facts can enter nodes/edges or Neo4j. Source
rights are checked again at import, including citation sources. A config toggle alone
does not establish an applicable iTunes KG grant. Wikidata uses CC0; Wikipedia keeps
attribution, revision/history links and CC BY-SA basis. Seed assertions do not verify
cross-source identity or musical relationships.

## Identity and semantic safeguards

Stored internal IDs survive rename/rerun. Exact source IDs or reviewed identifier links
take priority; aliases and contextual metadata generate review candidates only. Same
name never merges artists; Gió requires human review. Custom artists need no Wikipedia,
Wikidata or iTunes ID. Official URLs and actual reviewed evidence can support a custom
identity. Composer, producer or featured roles are never inferred from titles or
artistName. Album CONTAINS Song requires matching collectionId + trackId in a collection
lookup. Artist RELEASED Album requires explicit artistId and a verified artist mapping.
Song is a recording identified by track ID; different IDs stay separate unless a
reviewed mapping proves equivalence. Work-only credits are not propagated to recordings.
Band-only credits are not expanded to individual members under the fixed schema.

## Limitations and next acceptance step

Failures and per-seed tasks: `adapter_status.json`, `discovery_summary.csv` and
`checkpoint.json`. `review_queue.csv` refers to temporary discovery receipts; external
catalog candidates are not promoted to permanent graph facts. Complete iTunes
discography/credits are not guaranteed. Lookup entity=song and entity=album are used
only with documented IDs; no undocumented offset/pagination is invented.

Require real API success, manually reviewed identity matches, at least 37 correct of
40 stratified edges (uncertain is not correct), sufficient source coverage and actual
storage permission before importing/scaling. A small sample is an operational gate,
not statistical proof of population precision. If sources cannot support 10 real
relation types/2,000+ nodes/5,000+ edges, report ADJUST/STOP without padding facts.
The completed correct small graph remains the priority over expansion targets.
"""
    (output / "smoke_report.md").write_text(report, encoding="utf-8")


def _run_pilot(root, *, run_id="itunes-wiki-pilot-001", resume=False, seed_file=None):
    import re
    root = Path(root)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", run_id):
        raise ValueError("Invalid run ID")
    cfg, rights = configuration(root)
    seeds, registry = load_pilot_identities(seed_file or root / "config/artists.csv", root / "config/identity_mappings.csv", rights,
                                          allowed_sources={"custom", "itunes", "wikipedia", "wikidata"})
    if not seeds:
        raise ValueError("No seeds configured")
    seeds.sort(key=lambda r: (int(r.get("priority", 100)), r["seed_id"]))
    selected, deferred = seeds[:cfg["pilot_size"]], seeds[cfg["pilot_size"]:]
    output = root / "data/runs" / run_id
    if output.exists() and not resume:
        raise FileExistsError(output)
    output.mkdir(parents=True, exist_ok=True)
    if resume:
        for review_file in ["manual_review.csv", "matching_review.csv"]:
            if (output / review_file).exists() and any(r["label"] for r in read_csv(output / review_file)):
                raise ValueError("Resume would replace human review; use a new run ID")
    fingerprint = hashlib.sha256(b"".join(Path(p).read_bytes() for p in [seed_file or root / "config/artists.csv",
        root / "config/identity_mappings.csv", root / "config/itunes_pilot.yaml", root / "config/source_rights.yaml"])).hexdigest()
    if resume and (output / "run_manifest.json").exists():
        old = json.loads((output / "run_manifest.json").read_text())
        if old.get("configuration_fingerprint") != fingerprint:
            raise ValueError("Configuration changed; use a new run ID instead of resuming")
    manifest = {"pipeline": PIPELINE, "run_id": run_id, "mode": "live", "created_at": datetime.now(timezone.utc).isoformat(),
                "selected_local_ids": [r["seed_id"] for r in selected], "deferred_local_ids": [r["seed_id"] for r in deferred], "full_scale_enabled": False,
                "configuration_fingerprint": fingerprint}
    save_json(output / "run_manifest.json", manifest)
    network = diagnose(root)
    save_json(output / "environment.json", network)
    limiter = RateLimiter(root / "data/discovery/itunes-rate.state", requests_per_minute=cfg["requests_per_minute"])
    itunes = ITunesAdapter(limiter=limiter, cache_dir=root / "data/discovery/itunes", checkpoint=output / "checkpoint.json", policy=rights,
                          timeout=cfg["timeout"], retries=cfg["retries"], request_budget=cfg["max_requests"], ttl=cfg["discovery_ttl"], limit=cfg["limit"])
    wiki = WikipediaWikidataAdapter(http=HTTPClient(timeout=cfg["timeout"], retries=cfg["retries"], request_budget=cfg["max_requests"]),
                                    user_agent=os.getenv("WIKIPEDIA_USER_AGENT"), cache_dir=root / "data/raw/wikipedia", max_requests=cfg["max_requests"])
    graph = Graph()
    # Never put unresolved/custom seed placeholders into the verified KG.
    for node in registry.nodes.values():
        if node.properties.get("verification_status") == "human_verified":
            for source in node.properties.get("source_ids", {}):
                rights.require(source, "kg_storage")
            graph.add_node(node)
    ready = {s: network["targets"][s]["http_status"] == 200 for s in ["itunes", "wikidata", "wikipedia"]}
    stopped = {}
    status = {"errors": [{"source": s, "phase": "preflight", "category": r["status"], "http_status": r["http_status"]}
                         for s,r in network["targets"].items() if r["http_status"] != 200],
              "preflight_attempts": len(network["targets"]), "source_calls": {},
              "neo4j": {"status": "not_imported_pilot_not_accepted"}, "full_crawl_started": False}
    summaries, queues, wiki_candidates, reviews = [], [], [], []
    catalog_preview = CatalogPreview()
    for seed in selected:
        node = registry.by_external("custom", seed["seed_id"])
        row = {"local_id": seed["seed_id"], "name": seed["name"], "identity_status": node.properties["verification_status"],
               "itunes_status": "blocked_network_or_api", "artist_candidates": "", "song_candidates": "", "album_candidates": "",
               "relationship_candidates": "",
               "exact_name_candidates": "", "suggested_source_rank": "", "verified_profiles_observed": 0,
               "selected_profiles_observed": 0, "profile_selection": "not_attempted",
               "verified_match_observed": False, "complete_discography": False, "wikidata_status": "blocked_network_or_api", "wikipedia_status": "blocked_network_or_api"}
        for source, reason in stopped.items():
            row[source + "_status"] = "suspended_after_api_error:" + reason
        if ready["itunes"]:
            try:
                artists = itunes.search_artist(seed["name"])
                artist_receipt = dict(itunes.last_receipt)
                queues.append({"local_id": seed["seed_id"], "source": "itunes", "query_key": itunes.last_receipt["query_key"], "task": "artist_identity", "status": "manual_review_required", "candidate_count": len(artists)})
                rejected_ids = registry.catalog_rejections.get(node.id, [])
                known_ids = [value for value in dict.fromkeys(registry.catalog_matches.get(node.id, []) + source_ids_for(node, "itunes")) if value not in rejected_ids]
                selected_ids, selection_basis = select_itunes_profiles(artists, known_ids, rejected_ids, cfg.get("profile_selection", "first_result"))
                row["profile_selection"] = selection_basis
                songs = itunes.search_songs(seed["name"])
                queues.append({"local_id": seed["seed_id"], "source": "itunes", "query_key": itunes.last_receipt["query_key"], "task": "song_identity", "status": "candidate_only", "candidate_count": len(songs)})
                albums = itunes.search_albums(seed["name"])
                queues.append({"local_id": seed["seed_id"], "source": "itunes", "query_key": itunes.last_receipt["query_key"], "task": "album_identity", "status": "candidate_only", "candidate_count": len(albums)})
                row.update(itunes_status="discovery_completed", artist_candidates=len(artists), song_candidates=len(songs), album_candidates=len(albums), relationship_candidates=0)
                proposals = rank_itunes_candidates(seed, artists, songs, albums, known_ids, rejected_ids)
                itunes.save_matching_proposals(artist_receipt, proposals)
                row["exact_name_candidates"] = sum(p["exact_name_or_alias"] for p in proposals)
                proposed = next((p for p in proposals if p["status"] != "rejected_profile"), None)
                row["suggested_source_rank"] = proposed["source_rank"] if proposed else ""
                seen_albums = set()
                for known_id in selected_ids:
                    identity = itunes.lookup_artist(known_id)
                    profile_observed = any(r.get("wrapperType") == "artist" and str(r.get("artistId")) == str(known_id) for r in identity)
                    if not profile_observed:
                        continue
                    catalog_preview.observe_artist(known_id, identity)
                    row["selected_profiles_observed"] += 1
                    if known_id in known_ids:
                        row["verified_match_observed"] = True
                        row["verified_profiles_observed"] += 1
                    artist_songs = itunes.lookup_artist_songs(known_id)
                    catalog_preview.observe_songs(artist_songs, known_id)
                    artist_albums = itunes.lookup_artist_albums(known_id)
                    catalog_preview.observe_albums(known_id, artist_albums)
                    from .catalog_rules import release_kind
                    for album in [a for a in artist_albums if a.get("wrapperType") == "collection" and release_kind(a) == "multi_track"][:cfg["max_album_lookups"]]:
                        if album["collectionId"] in seen_albums:
                            continue
                        seen_albums.add(album["collectionId"])
                        records = itunes.lookup_album(album["collectionId"])
                        catalog_preview.observe_tracklist(known_id, album["collectionId"], records)
                        relationships = sum(r.get("kind") == "song" and str(r.get("collectionId")) == str(album["collectionId"]) for r in records)
                        row["relationship_candidates"] += relationships
                        queues.append({"local_id": seed["seed_id"], "source": "itunes", "query_key": itunes.last_receipt["query_key"], "task": "collection_relationship_review", "status": "rights_and_evidence_review_required", "candidate_count": relationships})
                        if rights.permitted("itunes", "kg_storage") and known_id in known_ids:
                            ingest_collection(album["collectionId"], records, registry, graph, rights)
            except APIError as exc:
                row["itunes_status"] = exc.category
                ready["itunes"] = False
                stopped["itunes"] = exc.category
                status["errors"].append({"local_id": seed["seed_id"], "source": "itunes", "category": exc.category})
        for source in ["wikidata", "wikipedia"]:
            if not ready[source]:
                continue
            try:
                found = wiki.search_artist(seed["name"], seed["aliases"].split("|")[:cfg["max_alias_queries"]]) if source == "wikidata" else wiki.wikipedia_candidates(seed.get("wikipedia_title") or seed["name"])
                wiki_candidates.append({"local_id": seed["seed_id"], "source": source, "candidates": found,
                                        "assessment": [assess_match(seed, c, node, source) for c in found]})
                row[source + "_status"] = "candidate_only" if found else "no_candidates_in_bounded_query"
            except APIError as exc:
                ready[source] = False
                stopped[source] = exc.category
                row[source + "_status"] = exc.category
                status["errors"].append({"local_id": seed["seed_id"], "source": source, "category": exc.category})
        summaries.append(row)
        reviews.append({"local_id": seed["seed_id"], "entity_id": node.id, "name": seed["name"], "label": "", "reviewer": "", "reviewed_at": "", "evidence_reference": "",
                        "notes": "Ambiguous: do not auto-match" if node.properties["ambiguous"] else ""})
    for node in list(registry.nodes.values()):
        if node.properties.get("verification_status") != "human_verified":
            continue
        qid = node.properties.get("source_ids", {}).get("wikidata")
        if qid and ready["wikidata"]:
            try:
                wiki.extract_structured_relationships(wiki.get_wikidata_entity(qid), registry, graph, rights)
            except APIError as exc:
                ready["wikidata"] = False
                status["errors"].append({"source": "wikidata", "category": exc.category})
        title = node.properties.get("wikipedia_title")
        if title and ready["wikipedia"]:
            try:
                wiki.extract_referenced_facts(wiki.get_wikipedia_page(title), registry, graph, rights)
            except APIError as exc:
                ready["wikipedia"] = False
                status["errors"].append({"source": "wikipedia", "category": exc.category})
    validate_experimental_evidence(graph, rights)
    export_graph(graph, output)
    write_csv(output / "discovery_summary.csv", summaries, list(summaries[0]))
    write_csv(output / "matching_review.csv", reviews, list(reviews[0]))
    save_json(output / "matching_manifest.json", {r["local_id"]: hashlib.sha256(json.dumps([r["local_id"],r["entity_id"],r["name"]], ensure_ascii=False).encode()).hexdigest() for r in reviews})
    write_csv(output / "review_queue.csv", queues, ["local_id", "source", "query_key", "task", "status", "candidate_count"])
    write_csv(output / "relationship_coverage.csv", support_matrix(graph), list(support_matrix(graph)[0]))
    save_json(output / "identity_candidates.json", wiki_candidates)
    save_json(output / "source_rights.json", rights.describe())
    if rights.permitted("itunes", "diagnostic_metrics"):
        save_json(output / "catalog_preview_counts.json", catalog_preview.counts())
    if not (output / "checkpoint.json").exists():
        save_json(output / "checkpoint.json", {"status": "no_catalog_requests_started_preflight_failed", "completed_tasks": 0})
    create_review(graph, output, run_id)
    metrics = build_metrics(graph, output, manifest, summaries)
    metrics["decision"] = decide(metrics, cfg, rights)
    metrics["live_smoke_passed"] = metrics["decision"] == "GO"
    status["source_calls"] = {"itunes": itunes.http.stats, "wikipedia_wikidata": wiki.http.stats}
    save_json(output / "adapter_status.json", status)
    save_json(output / "metrics.json", metrics)
    render_report(output, metrics, network, rights, status)
    hashes(output)
    return output, metrics


def run_pilot(root, *, run_id="itunes-wiki-pilot-001", resume=False, seed_file=None):
    import fcntl
    import re
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", run_id):
        raise ValueError("Invalid run ID")
    lock_dir = Path(root) / "data/runs/.locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / (run_id + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("This run is already in progress") from None
        return _run_pilot(root, run_id=run_id, resume=resume, seed_file=seed_file)


def refresh_report(root, output):
    root, output = Path(root), Path(output)
    cfg, rights = configuration(root)
    manifest = json.loads((output / "run_manifest.json").read_text())
    if manifest.get("pipeline") != PIPELINE:
        raise ValueError("This is a historical pipeline run; do not overwrite it")
    graph = load_graph(output)
    validate_experimental_evidence(graph, rights)
    summaries = read_csv(output / "discovery_summary.csv")
    metrics = build_metrics(graph, output, manifest, summaries)
    metrics["decision"] = decide(metrics, cfg, rights)
    metrics["live_smoke_passed"] = metrics["decision"] == "GO"
    save_json(output / "metrics.json", metrics)
    network = json.loads((output / "environment.json").read_text())
    status = json.loads((output / "adapter_status.json").read_text())
    for source, record in network["targets"].items():
        if record["http_status"] != 200 and not any(e.get("source") == source and e.get("phase") == "preflight" for e in status["errors"]):
            status["errors"].append({"source": source, "phase": "preflight", "category": record["status"], "http_status": record["http_status"]})
    status["preflight_attempts"] = len(network["targets"])
    save_json(output / "adapter_status.json", status)
    render_report(output, metrics, network, rights, status)
    hashes(output)
    return metrics


def import_pilot(root, output):
    root, output = Path(root), Path(output)
    metrics = refresh_report(root, output)
    _, rights = configuration(root)
    graph = load_graph(output)
    if not graph.edges or not metrics["manual_precision"]["passed"]:
        raise ValueError("Import blocked: no evidenced graph / manual precision gate not passed")
    if metrics["artist_matching_accuracy"]["accuracy"] is None or metrics["artist_matching_accuracy"]["accuracy"] < 0.95:
        raise ValueError("Import blocked: matching accuracy not established")
    validate_experimental_evidence(graph, rights)
    from neo4j import GraphDatabase
    username = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
    if not username or not os.getenv("NEO4J_URI") or not os.getenv("NEO4J_PASSWORD"):
        raise ValueError("Neo4j credentials missing")
    with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(username, os.environ["NEO4J_PASSWORD"]), connection_timeout=8) as driver:
        driver.verify_connectivity()
        result = import_graph(driver, graph, run_id=metrics["run_id"], database=os.getenv("NEO4J_DATABASE", "neo4j"))
    status = json.loads((output / "adapter_status.json").read_text())
    status["neo4j"] = result
    save_json(output / "adapter_status.json", status)
    refresh_report(root, output)
    return result
