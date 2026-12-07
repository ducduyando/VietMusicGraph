"""Experiment contracts for graph, extraction and retrieval evaluation."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Task(StrEnum):
    NER = "ner"
    RELATION_EXTRACTION = "relation_extraction"
    ENTITY_LINKING = "entity_linking"
    GRAPH_QUALITY = "graph_quality"
    RETRIEVAL = "retrieval_quality"
    MULTI_HOP_QA = "multi_hop_qa"


@dataclass(frozen=True)
class EvaluationInput:
    task: Task
    dataset_id: str
    gold_checksum: str
    prediction_artifact: str
    seed: int
    snapshot_id: str | None = None


@dataclass(frozen=True)
class EvaluationResult:
    inputs: EvaluationInput
    counts: Mapping[str, int]
    metrics: Mapping[str, float | None]
    method: str


class Evaluator(Protocol):
    def evaluate(self, inputs: EvaluationInput) -> EvaluationResult: ...
