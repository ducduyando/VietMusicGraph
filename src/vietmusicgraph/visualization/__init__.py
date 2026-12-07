"""View contracts for graph paths with source citations."""

from dataclasses import dataclass
from typing import Protocol

from vietmusicgraph.graphrag import ReasoningPath
from vietmusicgraph.knowledge_graph.contracts import SourceRecord


@dataclass(frozen=True)
class PathView:
    snapshot_id: str
    path: ReasoningPath
    citations: tuple[SourceRecord, ...]


class PathRenderer(Protocol):
    def render(self, view: PathView) -> str: ...
