"""Typed settings with project-relative paths."""

from dataclasses import dataclass, fields
from pathlib import Path

import yaml


@dataclass(frozen=True)
class PipelineConfig:
    artist_seeds: Path
    identity_locks: Path
    identity_mappings: Path
    role_overrides: Path
    competition_seeds: Path
    competition_programs: Path
    source_rights: Path
    cache_dir: Path
    output_dir: Path
    wiki_replay_dirs: tuple[Path, ...]
    max_depth: int
    max_steps: int
    request_budget: int
    wiki_budget: int
    seed: int

    @classmethod
    def load(cls, path: Path, root: Path) -> "PipelineConfig":
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        expected = {field.name for field in fields(cls)}
        if not isinstance(data, dict) or set(data) != expected:
            raise ValueError("Configuration keys must match configs/pipeline.yaml")
        number_fields = ("max_depth", "max_steps", "request_budget", "wiki_budget", "seed")
        for key in number_fields:
            if type(data[key]) is not int or data[key] < 0:
                raise ValueError(f"{key} must be a nonnegative integer")
        for key in expected - {*number_fields, "wiki_replay_dirs"}:
            if not isinstance(data[key], str) or not data[key].strip():
                raise ValueError(f"{key} must be a path")
            data[key] = root / data[key]
        directories = data["wiki_replay_dirs"]
        if not isinstance(directories, list) or any(
            not isinstance(entry, str) or not entry for entry in directories
        ):
            raise ValueError("wiki_replay_dirs must contain paths")
        data["wiki_replay_dirs"] = tuple(root / entry for entry in directories)
        return cls(**data)
