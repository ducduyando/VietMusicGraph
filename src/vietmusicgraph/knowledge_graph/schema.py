"""Central conformance checks for canonical and six-node historical previews."""

import json
from hashlib import sha256
from importlib.resources import files

import yaml

from .contracts import DataRightsStatus, GraphSnapshot, ValidationStatus
from .evidence import FIELDS, edge_evidence, evidence_record

SCHEMA_DOCUMENT = yaml.safe_load(
    files("vietmusicgraph.configs").joinpath("graph_schema.yaml").read_text(encoding="utf-8")
)
SCHEMA_VERSION = SCHEMA_DOCUMENT["version"]
READABLE_SCHEMA_VERSIONS = {"vmg-kg-1", SCHEMA_VERSION}
TOPIC_RELATIONS = {
    "WROTE_EXCLUSIVELY_FOR",
    "PERFORMED_WITH",
    "MEMBER_OF",
    "CO_FOUNDED_GROUP_WITH",
    "MANAGED_BY",
    "SIGNED_TO_LABEL",
}
SYMMETRIC_RELATIONS = {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"}
NODE_TYPES = tuple(SCHEMA_DOCUMENT["entities"])
SCHEMA = {
    relation: (tuple(source), target) for relation, (source, target) in SCHEMA_DOCUMENT["relations"].items()
}


def relationship_key(row):
    ends = (row["source"], row["target"])
    if row["relation"] in SYMMETRIC_RELATIONS:
        ends = sorted(ends)
    return (
        ends[0],
        row["relation"],
        ends[1],
        row.get("relationship_scope") or row.get("stage_scope") or row.get("competition_id") or "",
    )


def relationship_id(row) -> str:
    """Use the legacy Neo4j scoped edge ID to preserve published query semantics."""
    return sha256(json.dumps(relationship_key(row)).encode()).hexdigest()


def _unique(items, key=lambda x: x):
    keys = set()
    for item in items:
        value = key(item)
        if not value or value in keys:
            raise ValueError(f"Missing or duplicate ID/key: {value!r}")
        keys.add(value)
    return keys


def _direction(relation, source_kind, target_kind):
    if relation not in SCHEMA:
        raise ValueError(f"Unknown relationship type: {relation}")
    allowed_sources, allowed_target = SCHEMA[relation]
    if source_kind not in allowed_sources or target_kind != allowed_target:
        raise ValueError(f"Invalid relationship direction: {relation}")


def validate_preview(preview: dict) -> None:
    version = preview.get("schema_version", SCHEMA_VERSION)
    if version not in READABLE_SCHEMA_VERSIONS:
        raise ValueError("Unsupported graph schema version")
    nodes, edges = preview["nodes"], preview["edges"]
    _unique(nodes, lambda node: node["id"])
    _unique(edges, relationship_key)
    _unique(edges, lambda row: row.get("edge_id", relationship_id(row)))
    kinds = {}
    for row in nodes:
        if any(not row.get(field) for field in SCHEMA_DOCUMENT["entity_required"]):
            raise ValueError("Missing required entity property")
        if row["type"] not in NODE_TYPES:
            raise ValueError(f"Unknown entity type: {row['type']}")
        if row["type"] == "Organization" and (version == "vmg-kg-1" or not row.get("organization_roles")):
            raise ValueError("Organization requires functional roles in schema v2")
        if row.get("run_id") != preview["run_id"]:
            raise ValueError("Entity outside run namespace")
        kinds[row["id"]] = row["type"]
    for row in edges:
        if any(not row.get(field) for field in SCHEMA_DOCUMENT["relationship_required"]):
            raise ValueError("Missing required relationship property or evidence")
        if row.get("run_id") != preview["run_id"]:
            raise ValueError("Relationship outside run namespace")
        if row["source"] not in kinds or row["target"] not in kinds:
            raise ValueError("Relationship has missing endpoint")
        _direction(row["relation"], kinds[row["source"]], kinds[row["target"]])
        if row["relation"] in TOPIC_RELATIONS and version == "vmg-kg-1":
            raise ValueError("Topic relation requires schema v2")
        if row["relation"] in SYMMETRIC_RELATIONS and row["source"] >= row["target"]:
            raise ValueError("Symmetric relationships require distinct canonical endpoint order")
        status = ValidationStatus(row["validation_status"])
        DataRightsStatus(row["storage_rights"])
        records = edge_evidence(row)
        if "evidence_records" in row and (
            not row["evidence_records"]
            or evidence_record(row)["id"] not in {record.get("id") for record in records}
        ):
            raise ValueError("Multi-evidence requires the original edge evidence")
        _unique(records, lambda record: record["id"])
        for record in records:
            if (
                not all(record.get(field) for field in FIELDS)
                or evidence_record(record)["id"] != record["id"]
            ):
                raise ValueError("Invalid relationship evidence record")
            status_at_source = ValidationStatus(record["validation_status"])
            DataRightsStatus(record["storage_rights"])
            if status_at_source == ValidationStatus.HUMAN_VERIFIED and not all(
                record.get(field) for field in ("reviewer", "reviewed_at")
            ):
                raise ValueError("Human verification on evidence requires reviewer and reviewed_at")
        if row["relation"] == "CATALOG_ASSOCIATION" and status != ValidationStatus.CATALOG_DISCOVERY:
            raise ValueError("Catalog links require the catalog discovery status")
        if row.get("edge_id") and row["edge_id"] != relationship_id(row):
            raise ValueError("Relationship ID does not match its scoped key")
        if status == ValidationStatus.HUMAN_VERIFIED and not all(
            row.get(k) for k in ("reviewer", "reviewed_at")
        ):
            raise ValueError("Human verification requires reviewer and reviewed_at")


def validate_snapshot(snapshot: GraphSnapshot) -> None:
    if snapshot.schema_version not in READABLE_SCHEMA_VERSIONS:
        raise ValueError("Unsupported graph schema version")
    ids = _unique(snapshot.entities, lambda node: node.id)
    evidence = _unique(snapshot.evidence, lambda record: record.id)
    sources = _unique(snapshot.source_records, lambda record: record.id)
    _unique(snapshot.relationships, lambda edge: edge.id)
    _unique(
        snapshot.relationships,
        lambda edge: relationship_key(
            {**edge.properties, "source": edge.source, "target": edge.target, "relation": edge.type}
        ),
    )
    kinds = {node.id: node.type for node in snapshot.entities}
    for node in snapshot.entities:
        if node.type not in NODE_TYPES or not node.name or set(node.provenance) - sources:
            raise ValueError(f"Invalid entity: {node.id}")
        ValidationStatus(node.validation_status)
    for record in snapshot.source_records:
        if not record.url or not record.reference:
            raise ValueError(f"Incomplete source record: {record.id}")
        DataRightsStatus(record.rights)
    for record in snapshot.evidence:
        if not record.text or record.source_record_id not in sources:
            raise ValueError(f"Missing source or text for evidence: {record.id}")
    for edge in snapshot.relationships:
        if edge.source not in ids or edge.target not in ids:
            raise ValueError(f"Missing endpoint: {edge.id}")
        _direction(edge.type, kinds[edge.source], kinds[edge.target])
        status = ValidationStatus(edge.validation_status)
        DataRightsStatus(edge.source_rights_status)
        if edge.type == "CATALOG_ASSOCIATION" and status != ValidationStatus.CATALOG_DISCOVERY:
            raise ValueError("Catalog links require the catalog discovery status")
        if status == ValidationStatus.HUMAN_VERIFIED and not all(
            edge.properties.get(k) for k in ("reviewer", "reviewed_at")
        ):
            raise ValueError("Human verification requires reviewer and reviewed_at")
        if not edge.extraction_method or not edge.evidence_refs or set(edge.evidence_refs) - evidence:
            raise ValueError(f"Invalid evidence references: {edge.id}")
