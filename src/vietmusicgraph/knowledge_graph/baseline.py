"""Phase 0 recovery, comparison and immutable local G0 creation."""

from collections import Counter
from urllib.parse import urlsplit

from vietmusicgraph.core.io import atomic_json, atomic_text, read_csv, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.evaluation.graph_quality import audit_graph, eligibility, review_rows
from vietmusicgraph.ingestion.pipeline import _commit

from .evidence import edge_evidence
from .schema import SCHEMA_DOCUMENT, relationship_id, validate_preview
from .snapshot import export_run, verify_run


def _kind(path):
    name = path.name
    if name in {"preview.json", "nodes.csv", "edges.csv", "graph.json"}:
        return "graph_export"
    if "checkpoint" in name or name == "state.json":
        return "checkpoint"
    if "wikipedia" in path.parts or any("wiki_v" in part for part in path.parts):
        return "source_cache"
    if "registry" in name or "identity" in name:
        return "registry_or_identity"
    if path.suffix in {".csv", ".jsonl"}:
        return "tabular_export"
    return "run_metadata_or_report"


def inventory(extracted):
    return [
        {
            "path": p.relative_to(extracted).as_posix(),
            "type": _kind(p),
            "size_bytes": p.stat().st_size,
            "sha256": sha256(p),
            "status": "recovered_local_rights_review",
        }
        for p in sorted(extracted.rglob("*"))
        if p.is_file()
    ]


def read_historical(path):
    if path.suffix == ".csv":
        nodes = read_csv(path)
        edges = read_csv(path.with_name("edges.csv"))
        return {"run_id": path.parent.name, "nodes": nodes, "edges": edges}
    data = read_json(path)
    if not isinstance(data.get("nodes"), list) or not isinstance(data.get("edges"), list):
        raise ValueError("Not a node/edge export")
    return data


def compare(extracted):
    results = {}
    findings = []
    for path in sorted((extracted / "data/runs").glob("*/nodes.csv")):
        directory = path.parent
        if not (directory / "edges.csv").exists():
            continue
        preferred = directory / "preview.json"
        candidates = [preferred, path] if preferred.exists() else [path]
        for candidate in candidates:
            try:
                graph = read_historical(candidate)
                graph_metrics = audit_graph(graph)
            except (ValueError, TypeError, KeyError) as exc:
                findings.append(
                    {"path": candidate.relative_to(extracted).as_posix(), "error": type(exc).__name__}
                )
                continue
            if candidate == preferred or directory.name not in results:
                results[directory.name] = (candidate, graph, graph_metrics)
    for path in sorted((extracted / "data/runs").glob("*/preview.json")):
        if path.parent.name in results:
            continue
        try:
            graph = read_historical(path)
            results[path.parent.name] = (path, graph, audit_graph(graph))
        except (ValueError, TypeError, KeyError) as exc:
            findings.append({"path": path.relative_to(extracted).as_posix(), "error": type(exc).__name__})
    return results, findings


def _rank(metrics):
    integrity = metrics["integrity"]
    major = sum(value for key, value in integrity.items() if key != "missing_node_provenance")
    return (
        metrics["schema_validation"] == "pass",
        -major,
        metrics["relationships_by_rights"].get("CC-BY-SA_attribution_required", 0),
        metrics["eligibility"].get("strict", 0),
        len(metrics["nodes_by_type"]),
        metrics["connectivity"]["largest_ratio"] or 0,
    )


def _source_is_wikimedia(url):
    if not url:
        return False
    hostname = urlsplit(url).hostname or ""
    return hostname.endswith(".wikipedia.org") or hostname in {"www.wikidata.org", "wikidata.org"}


def rights_subset(preview):
    eligible_nodes = {
        node["id"]: node
        for node in preview["nodes"]
        if node.get("source_urls")
        and all(_source_is_wikimedia(url) for url in node["source_urls"])
        and not any(node.get(key) for key in ("itunes_artist_id", "itunes_track_id", "itunes_collection_id"))
        and not node["id"].startswith("itunes:")
    }
    edges = [
        edge
        for edge in preview["edges"]
        if edge["source"] in eligible_nodes
        and edge["target"] in eligible_nodes
        and all(
            record["storage_rights"] in {"permitted", "CC-BY-SA_attribution_required"}
            and _source_is_wikimedia(record["source_url"])
            for record in edge_evidence(edge)
        )
    ]
    linked = {key for edge in edges for key in (edge["source"], edge["target"])}
    run_id = preview["run_id"] + "-wikimedia"
    return {
        **preview,
        "run_id": run_id,
        "baseline_run_id": preview["run_id"],
        "nodes": [{**eligible_nodes[key], "run_id": run_id} for key in sorted(linked)],
        "edges": [{**edge, "run_id": run_id} for edge in edges],
    }


def _export(root, destination, graph, *, source, config, rights):
    if (destination / "manifest.json").exists():
        existing = verify_run(destination)
        if existing["id"] != graph["run_id"] or existing["configuration"] != config:
            raise FileExistsError(f"Different immutable run already exists at {destination.name}")
        return existing
    destination.mkdir(parents=True, exist_ok=True)
    jsonl(
        destination / "evidence.jsonl",
        (
            {"relationship_id": relationship_id(edge), **record}
            for edge in graph["edges"]
            for record in edge_evidence(edge)
        ),
    )
    atomic_json(destination / "schema.json", SCHEMA_DOCUMENT)
    atomic_text(destination / "README.md", "# G0 candidate snapshot\n\n" + rights + "\n")
    return export_run(
        destination,
        graph,
        configuration=config,
        sources=[source],
        code_commit=_commit(root),
        rights=rights,
        extra_files=("evidence.jsonl", "schema.json", "README.md"),
    )


def run_baseline(root, extracted, run_dir, reports, config_path, extraction, *, seed, action="run"):
    reports.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=True)
    checkpoints = run_dir / "phase0_checkpoint.json"
    inspection = inventory(extracted)
    write_table(reports / "artifact_inventory.csv", inspection)
    from vietmusicgraph.cli import _neo4j
    from argparse import Namespace

    try:
        neo4j = _neo4j(Namespace(action="check", database=None), root)
    except (ImportError, ValueError):
        neo4j = {"status": "driver_or_configuration_missing"}
    write_table(
        reports / "neo4j_snapshot_inventory.csv",
        [{"namespace": None, "status": neo4j["status"], "writes_performed": False}],
    )
    result = {
        "status": "recovered",
        "archive": extraction,
        "neo4j": neo4j,
        "artifact_types": dict(Counter(row["type"] for row in inspection)),
    }
    atomic_json(reports / "recovery_report.json", result)
    if action == "recover":
        return result
    candidates, findings = compare(extracted)
    eligible = {
        run: row
        for run, row in candidates.items()
        if row[2]["schema_validation"] == "pass"
        and not row[1].get("is_fixture")
        and row[2]["semantic_relationships"]
    }
    if not eligible:
        result.update(
            status="blocked",
            blocker="No canonical non-fixture snapshot with semantic edges",
            findings=findings,
        )
        atomic_json(reports / "recovery_report.json", result)
        return result
    name, (path, original, graph_metrics) = max(eligible.items(), key=lambda row: (_rank(row[1][2]), row[0]))
    comparison = []
    for run, (source, _, stats) in sorted(candidates.items()):
        comparison.append(
            {
                "run_id": run,
                "path": source.relative_to(extracted).as_posix(),
                "selected": run == name,
                "nodes": stats["nodes"],
                "semantic_relationships": stats["semantic_relationships"],
                "discovery_relationships": stats["discovery_relationships"],
                "strict_relationships": stats["eligibility"].get("strict", 0),
                "working_only_relationships": stats["eligibility"].get("working_only", 0),
                "wiki_attribution_relationships": stats["relationships_by_rights"].get(
                    "CC-BY-SA_attribution_required", 0
                ),
                "evidence_coverage": 1 - stats["integrity"]["missing_evidence"] / stats["relationships"]
                if stats["relationships"]
                else None,
                "schema_validation": stats["schema_validation"],
                "issues": stats["integrity"],
                "largest_component_ratio": stats["connectivity"]["largest_ratio"],
                "isolated_nodes": stats["connectivity"]["isolated"],
            }
        )
    write_table(reports / "snapshot_comparison.csv", comparison)
    result.update(
        selected_run=name,
        candidate_count=len(candidates),
        compatible_count=len(eligible),
        parse_failures=findings,
        selection="schema, structural integrity, attribution-scoped edges, strict coverage, types and connectivity",
    )
    atomic_json(reports / "recovery_report.json", result)
    atomic_json(reports / "graph_statistics.json", graph_metrics)
    atomic_json(reports / "artist_network_readiness.json", graph_metrics["artist_network_readiness"])
    for filename, metric in (
        ("node_type_distribution", "nodes_by_type"),
        ("relationship_type_distribution", "relationships_by_type"),
        ("validation_status_distribution", "relationships_by_status"),
        ("source_distribution", "relationships_by_source"),
        ("source_rights_audit", "relationships_by_rights"),
        ("graph_integrity", "integrity"),
    ):
        write_table(
            reports / f"{filename}.csv",
            [{"category": k, "count": v} for k, v in graph_metrics[metric].items()],
        )
    write_table(
        reports / "component_statistics.csv",
        [
            {"component_size": k, "count": v}
            for k, v in graph_metrics["connectivity"]["component_size_distribution"].items()
        ],
    )
    write_table(
        reports / "data_quality_issues.csv",
        [{"issue": key, "records": value} for key, value in graph_metrics["integrity"].items() if value],
        fields=("issue", "records"),
    )
    if action == "audit":
        return result
    identifier = run_dir.name + "-g0"
    graph = {
        "run_id": identifier,
        "scope": original["scope"],
        "baseline_run_id": original["run_id"],
        "nodes": [{**n, "run_id": identifier} for n in original["nodes"]],
        "edges": [
            {**e, "run_id": identifier, "experimental_eligibility": eligibility(e)} for e in original["edges"]
        ],
    }
    validate_preview(graph)
    source = path.relative_to(extracted).as_posix()
    identity = {
        "archive_sha256": extraction["sha256"],
        "source_sha256": sha256(path),
        "configuration_path": config_path.name,
        "configuration_sha256": sha256(config_path),
        "seed": seed,
    }
    destination = root / "data/snapshots/G0"
    manifest = _export(
        root,
        destination,
        graph,
        source=source,
        config=identity,
        rights="Private working baseline. Pending iTunes rights and Wikimedia attribution retained.",
    )
    subset = rights_subset(graph)
    if subset["edges"]:
        _export(
            root,
            root / "data/snapshots/G0-wikimedia",
            subset,
            source=source,
            config=identity,
            rights="Local Wikimedia-only derivative. Reuse requires attribution and applicable share-alike review.",
        )
    node_sample, relation_sample = review_rows(graph, seed)
    write_table(root / "data/annotations/entity_review_sample.csv", node_sample)
    write_table(root / "data/annotations/relationship_review_sample.csv", relation_sample)
    result.update(
        status="exported",
        output=destination.relative_to(root).as_posix(),
        snapshot_id=manifest["id"],
        public_candidate_subset={"nodes": len(subset["nodes"]), "edges": len(subset["edges"])},
        annotation_samples={"entities": len(node_sample), "relationships": len(relation_sample)},
    )
    atomic_json(checkpoints, result)
    atomic_json(reports / "recovery_report.json", result)
    return result
