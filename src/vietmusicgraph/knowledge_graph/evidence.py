"""Stable, backward-compatible edge evidence records."""

from hashlib import sha256
import json

FIELDS = (
    "source_url",
    "source_record",
    "evidence",
    "attribution_method",
    "validation_status",
    "storage_rights",
)
OPTIONAL = ("source_revision", "retrieved_at", "source_system", "reviewer", "reviewed_at")


def evidence_record(row: dict) -> dict:
    record = {field: row[field] for field in FIELDS}
    record.update({field: row[field] for field in OPTIONAL if row.get(field) is not None})
    # Retrieval time is an observation of the same evidence.
    identity = {field: value for field, value in record.items() if field != "retrieved_at"}
    identifier = sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"id": identifier, **record}


def edge_evidence(edge: dict) -> list[dict]:
    """Historical rows expose one record through their original scalar fields."""
    return edge.get("evidence_records") or [evidence_record(edge)]


def add_evidence(edge: dict, new: dict) -> None:
    records = {record["id"]: record for record in edge_evidence(edge)}
    record = evidence_record(new)
    records.setdefault(record["id"], record)
    edge["evidence_records"] = list(records.values())
