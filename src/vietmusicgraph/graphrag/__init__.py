"""Retrieval and evidence-grounded answer interfaces."""

from dataclasses import dataclass
from typing import Protocol

from vietmusicgraph.knowledge_graph.contracts import Entity, Relationship, SourceRecord


@dataclass(frozen=True)
class QueryPlan:
    question: str
    entity_queries: tuple[str, ...]
    allowed_relationships: tuple[str, ...]
    max_hops: int


@dataclass(frozen=True)
class RetrievalResult:
    entities: tuple[Entity, ...] = ()
    relationships: tuple[Relationship, ...] = ()
    text_chunk_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReasoningPath:
    entity_ids: tuple[str, ...]
    relationship_ids: tuple[str, ...]
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True)
class AnswerContext:
    retrieval: RetrievalResult
    paths: tuple[ReasoningPath, ...]
    evidence_refs: tuple[str, ...]
    sources: tuple[SourceRecord, ...]


@dataclass(frozen=True)
class AnswerResult:
    answer: str | None
    context: AnswerContext
    abstained: bool
    abstention_reason: str | None

    def __post_init__(self):
        if self.abstained:
            if self.answer is not None or not self.abstention_reason:
                raise ValueError("Abstention requires a reason and an absent answer")
        elif not self.answer or not self.context.sources or not self.context.evidence_refs:
            raise ValueError("Answer requires text, evidence references and source citations")


class EntityRetriever(Protocol):
    def entities(self, plan: QueryPlan, limit: int) -> RetrievalResult: ...


class GraphRetriever(Protocol):
    def graph(self, plan: QueryPlan, entity_ids: tuple[str, ...]) -> RetrievalResult: ...


class TextRetriever(Protocol):
    def text(self, plan: QueryPlan, limit: int) -> RetrievalResult: ...


class VectorRetriever(Protocol):
    def vector(self, plan: QueryPlan, limit: int) -> RetrievalResult: ...


class HybridRetriever(Protocol):
    def retrieve(self, plan: QueryPlan, limit: int) -> RetrievalResult: ...


class QueryPlanner(Protocol):
    def plan(self, question: str) -> QueryPlan: ...


class MultiHopReasoner(Protocol):
    def reason(self, plan: QueryPlan, retrieval: RetrievalResult) -> tuple[ReasoningPath, ...]: ...


class ContextBuilder(Protocol):
    def build(self, retrieval: RetrievalResult, paths: tuple[ReasoningPath, ...]) -> AnswerContext: ...


class AnswerGenerator(Protocol):
    def generate(self, plan: QueryPlan, context: AnswerContext) -> AnswerResult: ...
