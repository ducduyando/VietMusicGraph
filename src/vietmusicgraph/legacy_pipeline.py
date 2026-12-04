"""Bounded smoke orchestration. Full crawling has deliberately not been enabled."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
from .diagnostics import diagnose
from .evaluation import create_review, evaluate_review
from .fixtures import load_fixture_graph
from .graph import export_graph, import_graph, write_csv
from .http import APIError, HTTPClient
from .identity import load_verified_registry
from .metrics import calculate_metrics
from .models import Graph
from .extraction import extract_wikipedia
from .policy import CHECKED_ON, POLICY_URL, TERMS_URL, SPOTIFY_GRAPH_REASON
from .validation import validate_graph
from .wikipedia import WikipediaClient

log = logging.getLogger(__name__)


def json_file(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_settings(root):
    import yaml
    return yaml.safe_load((Path(root) / "config/settings.yaml").read_text())


def collect_wikipedia(root, settings, diagnostics, graph, registry, output):
    with (root / "config/seed_artists.csv").open(encoding="utf-8", newline="") as f:
        seeds = list(csv.DictReader(f))
    status = {"status": "not_attempted", "seed_count": len(seeds), "verified_seed_count": 0,
              "pages_fetched": 0, "pages_parsed": 0, "errors": [], "page_results": []}
    candidates = [{**seed, "live_status": "not_attempted", "candidate_page_id": "", "candidate_qid": ""} for seed in seeds]
    network = diagnostics["network"]["vi.wikipedia.org"]
    if network.get("https") != "reachable" or network.get("http_status") != 200:
        status["status"] = "blocked_network"
        for row in candidates:
            row["live_status"] = "blocked_network"
    else:
        cfg = settings["wikipedia"]
        http = HTTPClient(timeout=settings["network"]["timeout_seconds"], retries=settings["network"]["retries"],
                          max_wait=settings["network"]["max_retry_wait_seconds"])
        client = WikipediaClient(api_url=cfg["api_url"], cache_dir=root / "data/raw/wikipedia", ttl=cfg["cache_ttl_seconds"], http=http)
        status["status"] = "attempted"
        for row in candidates:
            try:
                found = client.identity_candidate(row["wikipedia_title"])
                row["live_status"] = "candidate_only"
                if len(found) == 1:
                    candidate = found[0]
                    row.update(candidate_page_id=candidate.get("pageid", ""), candidate_qid=candidate.get("wikidata_qid", ""),
                               live_status="ambiguous" if candidate["disambiguation"] else "missing" if candidate["missing"] else "candidate_only")
                known = registry.by_title(row["wikipedia_title"])
                if known and any(str(c["pageid"]) == known.source_id for c in found):
                    status["verified_seed_count"] += 1
            except APIError as exc:
                row["live_status"] = exc.category
                status["errors"].append({"title": row["wikipedia_title"], "error": exc.category})
                if exc.category in {"connection_error", "rate_limited", "retry_after_exceeds_budget"}:
                    break
        # Four pilot social sources are inspected even if they still need identity review.
        titles = list(dict.fromkeys(cfg["pilot_titles"] + [n.properties["wikipedia_title"] for n in registry.nodes.values()]))
        max_pages = min(int(cfg["max_pages"]), 24)
        for title in titles[:max_pages]:
            try:
                page = client.page(title)
                status["pages_fetched"] += 1
                result = extract_wikipedia(page, registry, graph)
                status["page_results"].append({"title": page.title, "pageid": page.pageid, "revision": page.revid, **result})
                status["pages_parsed"] += result["status"] == "parsed"
            except APIError as exc:
                status["errors"].append({"title": title, "error": exc.category})
                if exc.category in {"connection_error", "rate_limited", "retry_after_exceeds_budget"}:
                    break
        status["http_statistics"] = http.stats
    fields = list(seeds[0]) + ["live_status", "candidate_page_id", "candidate_qid"]
    write_csv(output / "identity_candidates.csv", candidates, fields)
    return status


def write_smoke_report(output, manifest, metrics, diagnostics, wikipedia, review):
    mode = manifest["mode"]
    node_types = ", ".join(f"{k}={v}" for k, v in metrics["nodes_per_type"].items())
    network = "\n".join(f"- `{host}`: DNS `{v['dns']}`, HTTPS `{v['https']}`" for host, v in diagnostics["network"].items())
    report = f"""# VietMusicGraph — Smoke report

Run: `{manifest['run_id']}` · Mode: `{mode}` · Recorded: {manifest['created_at']}

## Decision: STOP

{SPOTIFY_GRAPH_REASON}

This STOP applies to the requested Spotify-derived persistent research/analysis KG.
Wikipedia parsing and synthetic offline engineering tests may continue. No full-scale
crawler has run. Policy checked on {CHECKED_ON} via the browser research tool; that
tool's access does not establish network access from the Python runtime.

References: [Developer Policy III.13]({POLICY_URL}),
[Developer Terms IV.3]({TERMS_URL}). An approved research/data license or a change of
source/scope must resolve these restrictions before revisiting this decision.

## Actual results

- Total nodes: **{metrics['total_nodes']}**; original edges: **{metrics['total_edges']}**.
- Nodes: {node_types}.
- Active relation types: {metrics['active_relation_types']}/12.
- Fixture nodes/edges: {metrics['fixture_nodes']}/{metrics['fixture_edges']}.
- 16 seed Spotify/Wikipedia identities: **not automatically verified**.
- Wikipedia status: `{wikipedia['status']}`; fetched pages: {wikipedia['pages_fetched']}; parsed verified pages: {wikipedia['pages_parsed']}.
- Spotify live authentication: `{diagnostics['spotify']['authentication']}`.
- Spotify live endpoint permissions/schema/rate-limit behavior: **not established**.
- Neo4j status: `{diagnostics['neo4j']['status']}`.
- Manual sample: {review['sample_size']}/40; correct: {review['correct']}; uncertain: {review['uncertain']}; unreviewed: {review['unreviewed']}.
- Manual precision: **{review['precision'] if review['precision'] is not None else 'not measured'}**; quality gate: `{review['status']}`.

{'**All output facts in this offline run are synthetic fixtures; no live-data KPI is satisfied.**' if mode == 'offline' else '**Header-only CSV files mean no live facts were collected; they are not a successful pilot.**' if metrics['total_nodes'] == 0 else '**Partial live Wikipedia facts do not establish Spotify connectivity or full pilot success.**'}

## Runtime connectivity

{network}

Resolver/connection failures here do not prove external DNS is broken. Network
sandbox, proxy, routing and local resolver remain possible causes. Missing
credentials, HTTP 401, HTTP 403, TLS errors and HTTP 429 have separate diagnostics.
No high-volume rate-limit stress test was performed.

## Seven expansion questions

1. Enough Spotify data for 1,500–1,700 Song? **Unestablished**: no compliant live pilot.
2. Evidenced edges touching Song / unique Song: **{metrics['edges_touching_song_per_unique_song']}** in this run. Synthetic ratios cannot be extrapolated.
3. Relations supported by used Spotify response schemas: album artist credit for RELEASED and tracklist for CONTAINS. Artist credits alone do not establish featured/producer/songwriter roles; PERFORMED needs role confirmation.
4. Wikipedia parsers support AFFILIATED_WITH, CONTESTANT_IN, COACH_IN, JUDGE_IN, COACHED_BY and PERFORMED_AT from explicit fields/tables. Actual live coverage remains {wikipedia['pages_parsed']} verified pages.
5. PRODUCED and SONGWRITER_OF: **missing from the used public Spotify endpoints**. Only explicit Wikipedia recording credits are accepted; live reliability remains unmeasured.
6. At least 10 real relation types? **Not established**. Fixture coverage is parser coverage only.
7. At least 5,000 original edges without inflation? **Not established**. At 1,600 songs this needs about 3.125 total edges/song including social edges; do not count derived collaboration pairs.

## Identity, semantics and evidence

Song means a release-specific **recording identified by Spotify track ID** when
available. Remasters/live/remixes and different track IDs remain separate; matching
names or ISRC do not merge them automatically. A Wikipedia Song identity needs an
explicit recording match before extracting credits. Canonical IDs use source IDs
or stored UUIDs, never an artist name. Vietnamese accents are retained; accentless
matching is candidate generation only.

Edges require URL, source system, evidence and source record/revision. One fact per
(source, relation, target, context), with context used only for competition coaching.
Composer and lyricist collapse into SONGWRITER_OF. Projection pairs stay separate
from original edge totals. No pilot degree is interpreted as artist influence.

## Remaining issues and next actions

1. Resolve Spotify policy scope/permissions or approve a different primary source.
2. Run diagnostics on a host with permitted outbound HTTPS, then test app permissions
   independently of authentication. Do not bypass blocked endpoints.
3. Human-review all 16 identity mappings with independent evidence and canonical IDs;
   keep pending entries out of the graph. Review social source identities too.
4. Collect a real, permitted 100–150 recording pilot. Inspect source tables; extend
   conservative parsers where headers/recording identities are unsupported.
5. Sample **40 distinct real edges**, stratified by relation; a human labels correct,
   incorrect or uncertain and records reviewer/time. Require at least **37 correct**;
   uncertain never counts as correct. Do not pad a short sample.
6. Configure Neo4j and verify idempotent run-isolated import/counts live. Only then
   reconsider GO, graph size, source coverage and a seven-day expansion plan.

See `environment.json`, `metrics.json`, `review_manifest.json`, `identity_candidates.csv`
and `wikipedia_status.json` for machine-readable evidence. Zero denominators are null.
"""
    (output / "smoke_report.md").write_text(report, encoding="utf-8")


def run_smoke(root, *, mode="live", run_id=None, import_neo4j=True):
    root = Path(root)
    settings = load_settings(root)
    run_id = run_id or (settings["smoke"]["run_id"] if mode == "live" else "offline-fixture-001")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", run_id):
        raise ValueError("Invalid run ID")
    if mode not in {"live", "offline"}:
        raise ValueError("Mode must be live or offline")
    output = root / "data/runs" / run_id
    output.mkdir(parents=True, exist_ok=False)  # Never destroy an existing human review.
    manifest = {"run_id": run_id, "mode": mode, "created_at": datetime.now(timezone.utc).isoformat(),
                "decision": "STOP", "policy_checked_on": CHECKED_ON,
                "full_scale_enabled": False, "live_smoke_passed": False}
    json_file(output / "run_manifest.json", manifest)
    diagnostics = diagnose(offline=mode == "offline")
    json_file(output / "environment.json", diagnostics)
    if mode == "offline":
        graph, registry = load_fixture_graph(root / "tests/fixtures")
        wikipedia = {"status": "fixture_only", "pages_fetched": 0, "pages_parsed": 0}
        # Also document the 16 real seed identities as pending, never fixture-verified.
        collect_wikipedia(root, settings, diagnostics, Graph(), registry, output)
    else:
        graph = Graph()
        registry = load_verified_registry(root / "config/wiki_entities.csv")
        wikipedia = collect_wikipedia(root, settings, diagnostics, graph, registry, output)
    json_file(output / "wikipedia_status.json", wikipedia)
    export_graph(graph, output)
    write_csv(output / "identity_mapping.csv", registry.export_rows(), ["entity_id", "source_system", "source_id"])
    metrics = calculate_metrics(graph)
    create_review(graph, output, run_id, size=settings["smoke"]["review_size"], seed=settings["smoke"]["random_seed"])
    review = evaluate_review(graph, output)
    metrics.update(mode=mode, run_id=run_id, decision="STOP", live_smoke_passed=False, manual_precision=review,
                   identity_coverage={"seed_artists": 16, "verified_seed_artists": wikipedia.get("verified_seed_count", 0)})
    json_file(output / "metrics.json", metrics)
    if import_neo4j and mode == "live" and diagnostics["neo4j"]["credentials_complete"] and graph.nodes:
        try:
            from neo4j import GraphDatabase
            with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER"),
                                                                    os.environ["NEO4J_PASSWORD"]), connection_timeout=10) as driver:
                driver.verify_connectivity()
                diagnostics["neo4j"] = import_graph(driver, graph, run_id=run_id, database=os.getenv("NEO4J_DATABASE", "neo4j"))
        except Exception as exc:
            # Do not dump driver error text: it may contain a credential-bearing URI.
            diagnostics["neo4j"]["status"] = "failed_" + type(exc).__name__
    elif mode == "live":
        diagnostics["neo4j"]["status"] = "missing_credentials" if not diagnostics["neo4j"]["credentials_complete"] else "not_attempted_empty_graph"
    json_file(output / "environment.json", diagnostics)
    json_file(output / "validation.json", validate_graph(graph))
    write_smoke_report(output, manifest, metrics, diagnostics, wikipedia, review)
    json_file(output / "artifact_hashes.json", {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                               for p in sorted(output.iterdir()) if p.is_file() and p.name != "artifact_hashes.json"})
    log.info("Smoke artifacts written: %s; decision STOP", output)
    return output, metrics
