"""Deterministic interfaces for the derived artist collaboration network."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from vietmusicgraph.knowledge_graph.contracts import GraphSnapshot, ValidationStatus


@dataclass(frozen=True)
class NetworkConfig:
    seed: int
    baseline_samples: int = 100
    community_method: str = "louvain"
    allowed_statuses: tuple[ValidationStatus, ...] = (ValidationStatus.HUMAN_VERIFIED,)


@dataclass(frozen=True)
class ArtistNetwork:
    source_snapshot_id: str
    artist_ids: tuple[str, ...]
    collaborations: tuple[tuple[str, str, int], ...]


@dataclass(frozen=True)
class NetworkResult:
    snapshot_id: str
    configuration: NetworkConfig
    metrics: Mapping[str, float | None]
    artist_scores: Mapping[str, Mapping[str, float]]
    communities: Mapping[str, int]
    core_numbers: Mapping[str, int]


class ArtistNetworkProjection(Protocol):
    def project(self, snapshot: GraphSnapshot, config: NetworkConfig) -> ArtistNetwork: ...


class NetworkAnalysis(Protocol):
    def statistics(self, graph: ArtistNetwork, config: NetworkConfig) -> NetworkResult: ...
    def small_world(self, graph: ArtistNetwork, config: NetworkConfig) -> NetworkResult: ...
    def pagerank(self, graph: ArtistNetwork, config: NetworkConfig) -> NetworkResult: ...
    def centrality(self, graph: ArtistNetwork, config: NetworkConfig) -> NetworkResult: ...
    def communities(self, graph: ArtistNetwork, config: NetworkConfig) -> NetworkResult: ...
    def core_decomposition(self, graph: ArtistNetwork, config: NetworkConfig) -> NetworkResult: ...
