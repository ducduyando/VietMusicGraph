"""Contracts for evidence-bound Vietnamese text enrichment."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from vietmusicgraph.knowledge_graph.contracts import Entity, GraphSnapshot, Relationship, SourceRecord


@dataclass(frozen=True)
class Document:
    id: str
    source: SourceRecord
    language: str
    text: str


@dataclass(frozen=True)
class TextChunk:
    document_id: str
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class EntityMention:
    id: str
    chunk: TextChunk
    start: int
    end: int
    label: str


@dataclass(frozen=True)
class LinkedEntity:
    mention: EntityMention
    entity_id: str | None
    confidence: float


@dataclass(frozen=True)
class ExtractedRelation:
    source: LinkedEntity
    target: LinkedEntity
    type: str
    evidence_chunk: TextChunk


@dataclass(frozen=True)
class EvidenceRecord:
    id: str
    source: SourceRecord
    quote: TextChunk
    accepted_as_candidate: bool
    reason: str


@dataclass(frozen=True)
class EnrichmentResult:
    parent_snapshot: str
    entities: tuple[Entity, ...]
    candidate_relationships: tuple[Relationship, ...]
    evidence: tuple[EvidenceRecord, ...]


class CorpusBuilder(Protocol):
    def build(self, sources: Iterable[SourceRecord]) -> Iterable[Document]: ...


class NamedEntityRecognizer(Protocol):
    def recognize(self, chunk: TextChunk) -> Sequence[EntityMention]: ...


class RelationExtractor(Protocol):
    def extract(self, chunk: TextChunk, mentions: Sequence[LinkedEntity]) -> Sequence[ExtractedRelation]: ...


class EntityLinker(Protocol):
    def link(self, mention: EntityMention, snapshot: GraphSnapshot) -> LinkedEntity: ...


class EvidenceValidator(Protocol):
    def validate(self, relation: ExtractedRelation, document: Document) -> EvidenceRecord: ...


class GraphEnrichmentPipeline(Protocol):
    def enrich(self, snapshot: GraphSnapshot, documents: Iterable[Document]) -> EnrichmentResult: ...
