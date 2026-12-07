"""Small-language-model registry and configurable inference contracts."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, TypeVar

MAX_PARAMETERS = 9_000_000_000
T = TypeVar("T")


@dataclass(frozen=True)
class ModelConfig:
    id: str
    revision: str
    parameter_count: int
    languages: tuple[str, ...]

    def __post_init__(self):
        if type(self.parameter_count) is not int or not 1 <= self.parameter_count <= MAX_PARAMETERS:
            raise ValueError("Language model must declare 1 to 9,000,000,000 parameters")
        if not self.id or not self.revision:
            raise ValueError("Model ID and immutable revision are required")


class ModelRegistry:
    def __init__(self):
        self._models: dict[str, ModelConfig] = {}

    def register(self, model: ModelConfig) -> None:
        if model.id in self._models:
            raise ValueError(f"Model already registered: {model.id}")
        self._models[model.id] = model

    def get(self, model_id: str) -> ModelConfig:
        return self._models[model_id]


@dataclass(frozen=True)
class GenerationRequest:
    prompt: str
    max_new_tokens: int
    seed: int = 0
    json_schema: Mapping[str, object] | None = None


@dataclass(frozen=True)
class GenerationResult:
    model_id: str
    revision: str
    text: str
    input_tokens: int
    output_tokens: int
    finish_reason: str


class LanguageModelInterface(Protocol):
    config: ModelConfig

    def generate(self, request: GenerationRequest) -> GenerationResult: ...


class EmbeddingModelInterface(Protocol):
    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


def _unique_keys(entries):
    result = {}
    for key, value in entries:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")


@dataclass(frozen=True)
class StructuredOutputParser:
    def parse(self, text: str, validate: Callable[[dict[str, object]], T]) -> T:
        decoded = json.loads(text, object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
        if not isinstance(decoded, dict):
            raise ValueError("Expected one structured JSON object")
        return validate(decoded)
