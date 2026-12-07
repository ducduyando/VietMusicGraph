"""Typed contracts shared by snapshot readers and future research components."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class ValidationStatus(StrEnum):
    SOURCE_SUPPORTED_CANDIDATE = "source_supported_candidate"
    HUMAN_VERIFIED = "human_verified"
    INFERRED_CANDIDATE = "inferred_candidate"
    CATALOG_DISCOVERY = "catalog_discovery"
    REJECTED = "rejected"
    UNRESOLVED = "unresolved"


class DataRightsStatus(StrEnum):
    PERMITTED = "permitted"
    PENDING = "pending"
    ATTRIBUTION_REQUIRED = "CC-BY-SA_attribution_required"
    REVIEW_REQUIRED = "review_required"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class SourceRecord:
    id: str
    url: str
    reference: str
    revision: str | None = None
    rights: DataRightsStatus = DataRightsStatus.REVIEW_REQUIRED


@dataclass(frozen=True)
class Evidence:
    id: str
    source_record_id: str
    text: str


@dataclass(frozen=True)
class Entity:
    id: str
    type: str
    name: str
    aliases: tuple[str, ...] = ()
    external_identifiers: Mapping[str, str] = field(default_factory=dict)
    properties: Mapping[str, object] = field(default_factory=dict)
    provenance: tuple[str, ...] = ()
    validation_status: ValidationStatus = ValidationStatus.UNRESOLVED


@dataclass(frozen=True)
class Relationship:
    id: str
    source: str
    target: str
    type: str
    evidence_refs: tuple[str, ...]
    extraction_method: str
    validation_status: ValidationStatus
    source_rights_status: DataRightsStatus
    properties: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphSnapshot:
    id: str
    schema_version: str
    entities: tuple[Entity, ...]
    relationships: tuple[Relationship, ...]
    evidence: tuple[Evidence, ...]
    source_records: tuple[SourceRecord, ...]
    parent_snapshot: str | None = None
