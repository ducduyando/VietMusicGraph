"""Lossless preview I/O and private run manifests."""

import csv
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from vietmusicgraph.core.io import atomic_json, read_json, sha256

from .contracts import (
    DataRightsStatus,
    Entity,
    Evidence,
    GraphSnapshot,
    Relationship,
    SourceRecord,
    ValidationStatus,
)
from .evidence import edge_evidence
from .schema import (
    READABLE_SCHEMA_VERSIONS,
    SCHEMA_VERSION,
    relationship_id,
    validate_preview,
    validate_snapshot,
)


def _digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()


def read_preview(path: Path) -> dict:
    preview = read_json(path)
    validate_preview(preview)
    return preview


def to_snapshot(preview: dict) -> GraphSnapshot:
    validate_preview(preview)
    source_records = {}
    evidence = {}
    edges = []
    source_by_url = {}
    for row in preview["edges"]:
        rights = DataRightsStatus(row["storage_rights"])
        evidence_ids = []
        for assertion in edge_evidence(row):
            record_rights = DataRightsStatus(assertion["storage_rights"])
            revision = assertion.get("source_revision")
            record_id = _digest(assertion["source_url"], assertion["source_record"], record_rights, revision)
            source_records.setdefault(
                record_id,
                SourceRecord(
                    record_id,
                    assertion["source_url"],
                    assertion["source_record"],
                    str(revision) if revision is not None else None,
                    record_rights,
                ),
            )
            source_by_url.setdefault(assertion["source_url"], []).append(record_id)
            evidence_id = assertion["id"]
            evidence.setdefault(evidence_id, Evidence(evidence_id, record_id, assertion["evidence"]))
            evidence_ids.append(evidence_id)
        edges.append(
            Relationship(
                relationship_id(row),
                row["source"],
                row["target"],
                row["relation"],
                tuple(evidence_ids),
                row["attribution_method"],
                ValidationStatus(row["validation_status"]),
                rights,
                dict(row),
            )
        )
    nodes = []
    for row in preview["nodes"]:
        aliases = row.get("aliases") or ()
        if isinstance(aliases, str):
            aliases = aliases.split("|")
        ids = {
            key: str(row[key])
            for key in ("itunes_artist_id", "itunes_track_id", "itunes_collection_id", "wikidata_qid")
            if row.get(key)
        }
        provenance = []
        for url in row.get("source_urls", ()):
            if url in source_by_url:
                provenance.extend(source_by_url[url])
            else:
                record_id = _digest(url)
                source_records.setdefault(record_id, SourceRecord(record_id, url, url))
                provenance.append(record_id)
        nodes.append(
            Entity(
                row["id"],
                row["type"],
                row["name"],
                tuple(aliases),
                ids,
                dict(row),
                tuple(dict.fromkeys(provenance)),
            )
        )
    snapshot = GraphSnapshot(
        preview["run_id"],
        preview.get("schema_version", SCHEMA_VERSION),
        tuple(nodes),
        tuple(edges),
        tuple(evidence.values()),
        tuple(source_records.values()),
        preview.get("baseline_run_id"),
    )
    validate_snapshot(snapshot)
    return snapshot


def summarize(preview: dict) -> dict:
    validate_preview(preview)
    nodes, edges = preview["nodes"], preview["edges"]
    parents = {row["id"]: row["id"] for row in nodes}

    def root(node):
        while node != parents[node]:
            parents[node] = parents[parents[node]]
            node = parents[node]
        return node

    linked = set()
    for row in edges:
        source, target = row["source"], row["target"]
        linked.update((source, target))
        parents[root(source)] = root(target)
    components = Counter(root(node) for node in parents)
    ids = Counter(
        (row["type"], row[field])
        for row in nodes
        for field in ("itunes_artist_id", "itunes_track_id", "itunes_collection_id", "wikidata_qid")
        if row.get(field)
    )
    return {
        "nodes": len(nodes),
        "relationships": len(edges),
        "nodes_by_type": dict(Counter(row["type"] for row in nodes)),
        "relationships_by_type": dict(Counter(row["relation"] for row in edges)),
        "relationships_by_status": dict(Counter(row["validation_status"] for row in edges)),
        "relationships_by_rights": dict(Counter(row["storage_rights"] for row in edges)),
        "relationships_with_evidence": sum(bool(row.get("evidence")) for row in edges),
        "isolated_nodes": len(nodes) - len(linked),
        "weak_components": len(components),
        "largest_weak_component": max(components.values(), default=0),
        "duplicate_external_id_occurrences": sum(count - 1 for count in ids.values()),
    }


def _export_csv(path, rows, default_fields):
    fields = sorted({key for row in rows for key in row}) or default_fields
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
                    for key, value in row.items()
                }
            )


def export_run(
    directory: Path,
    preview: dict,
    *,
    configuration: dict,
    sources: list[str],
    code_commit: str | None,
    rights: str,
    extra_files: tuple[str, ...] = (),
    lifecycle: str = "G0",
) -> dict:
    """Call under the run lock. A completed manifest makes the run immutable."""
    manifest_path = directory / "manifest.json"
    if manifest_path.exists():
        raise FileExistsError(f"Run {preview['run_id']} already has a completed manifest")
    preview = {
        **preview,
        "schema_version": SCHEMA_VERSION,
        "edges": [{**row, "edge_id": relationship_id(row)} for row in preview["edges"]],
    }
    stats = summarize(preview)
    to_snapshot(preview)
    atomic_json(directory / "preview.json", preview)
    _export_csv(directory / "nodes.csv", preview["nodes"], ["id", "type", "name"])
    _export_csv(directory / "edges.csv", preview["edges"], ["edge_id", "source", "relation", "target"])
    atomic_json(directory / "metrics.json", stats)
    filenames = ("preview.json", "nodes.csv", "edges.csv", "metrics.json", *extra_files)
    if (directory / "discovery_audit.json").is_file():
        filenames += ("discovery_audit.json",)
    manifest = {
        "id": preview["run_id"],
        "lifecycle": lifecycle,
        "parent_snapshot": preview.get("baseline_run_id"),
        "schema_version": SCHEMA_VERSION,
        "created_at": datetime.now(UTC).isoformat(),
        "source_references": sources,
        "configuration": configuration,
        "code_commit": code_commit,
        "record_counts": stats,
        "checksums": {name: sha256(directory / name) for name in filenames},
        "validation_status": "schema_valid_candidate_preview",
        "source_rights_status": rights,
    }
    atomic_json(manifest_path, manifest)
    return manifest


def verify_run(directory: Path) -> dict:
    manifest = read_json(directory / "manifest.json")
    expected = {"preview.json", "nodes.csv", "edges.csv", "metrics.json"}
    names = set(manifest["checksums"])
    if manifest.get("lifecycle") == "atlas_integration_candidate":
        expected |= {"discovery.json", "discovery_audit.json"}
    if manifest.get("lifecycle") == "G3":
        expected |= {
            "parent_manifest.json",
            "discovery.json",
            "edge_decisions.csv",
            "before_after.csv",
            "source_rights.csv",
        }
    if manifest["schema_version"] not in READABLE_SCHEMA_VERSIONS or not expected <= names <= expected | {
        "discovery_audit.json",
        "evidence.jsonl",
        "schema.json",
        "README.md",
    }:
        raise ValueError("Unexpected manifest schema or file set")
    for name, expected_digest in manifest["checksums"].items():
        if sha256(directory / name) != expected_digest:
            raise ValueError(f"Checksum mismatch: {name}")
    preview = read_preview(directory / "preview.json")
    if (
        manifest["id"] != preview["run_id"]
        or manifest["schema_version"] != preview.get("schema_version", "vmg-kg-1")
        or manifest["record_counts"] != summarize(preview)
    ):
        raise ValueError("Manifest does not describe its graph")
    return manifest
