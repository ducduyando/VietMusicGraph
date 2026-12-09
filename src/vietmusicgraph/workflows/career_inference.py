"""Run the pinned local model on topic windows, retaining unreviewed proposals."""

import json
from itertools import zip_longest

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, file_lock, read_json, sha256
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.workflows.research_inputs import read_jsonl

PREDICATES = [
    "WROTE_EXCLUSIVELY_FOR",
    "PERFORMED_WITH",
    "MEMBER_OF",
    "CO_FOUNDED_GROUP_WITH",
    "MANAGED_BY",
    "SIGNED_TO_LABEL",
    "COACHED_BY",
]
FIELDS = ("subject", "predicate", "object", "evidence", "date", "event")
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["entities", "relations"],
    "properties": {
        "entities": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "type"],
                "properties": {
                    "name": {"type": "string"},
                    "type": {
                        "type": "string",
                        "enum": [
                            "Artist",
                            "Song",
                            "Album",
                            "Collective",
                            "Organization",
                            "Competition",
                            "Genre",
                        ],
                    },
                },
            },
        },
        "relations": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": list(FIELDS),
                "properties": {
                    **{key: {"type": "string"} for key in FIELDS if key != "predicate"},
                    "predicate": {"type": "string", "enum": PREDICATES},
                },
            },
        },
    },
}
PROMPT = (
    "Trích xuất quan hệ âm nhạc Việt Nam theo chứng cứ nguyên văn. "
    "Sáng tác riêng: người viết → ca sĩ được viết riêng, không suy từ người hát. "
    "Biểu diễn cùng: nghệ sĩ thực sự cùng biểu diễn; thành viên nhóm và đồng sáng lập tách riêng. "
    "Quản lý và hãng đĩa phải tách biệt. Phân biệt ký, chấm dứt và chưa rõ; để trống ngày nếu nguồn không nêu. "
    "Thầy–trò: học viên → huấn luyện viên có bằng chứng; cùng thi không đủ. Bỏ giá trị suy đoán hoặc phủ định. "
    "Trích dẫn chứa nguyên văn hai đầu quan hệ."
)

PRIORITY = (
    ("viết riêng", "dành riêng", "sáng tác độc quyền", "đo ni đóng giày"),
    ("ký hợp đồng", "chấm dứt", "hết hợp đồng", "rời công ty", "đầu quân", "quản lý"),
    ("song ca", "biểu diễn cùng", "cùng biểu diễn", "thành lập nhóm"),
)


def prioritized_rows(rows):
    normalized = [(row, match_key(row["text"])) for row in rows]
    queues = [[row for row, key in normalized if any(term in key for term in terms)] for terms in PRIORITY]
    seen = set()
    for group in zip_longest(*queues):
        for row in group:
            if row and row["chunk_id"] not in seen:
                seen.add(row["chunk_id"])
                yield row
    yield from (row for row in rows if row["chunk_id"] not in seen)


def _aligned(parsed, text):
    if (
        not isinstance(parsed, dict)
        or set(parsed) != {"entities", "relations"}
        or not all(isinstance(parsed[key], list) for key in ("entities", "relations"))
    ):
        raise ValueError("Invalid root structure")
    proposals = []
    for row in parsed["relations"][:4]:
        if (
            not isinstance(row, dict)
            or set(row) != set(FIELDS)
            or not all(isinstance(row[key], str) for key in FIELDS)
        ):
            continue
        quote = row["evidence"]
        left = text.find(quote)
        if (
            not left >= 0
            or not row["subject"]
            or not row["object"]
            or row["predicate"] not in PREDICATES
            or row["subject"] not in quote
            or row["object"] not in quote
            or text.find(quote, left + 1) != -1
        ):
            continue
        proposals.append({**row, "offset": left, "validation_status": "unreviewed_model_proposal"})
    return proposals


def infer_topic(root, source_root, output, budget, *, snapshot=None):
    if budget < 1:
        raise ValueError("Inference budget must be positive")
    windows = output / "topic_extraction_windows.jsonl"
    rows = list(prioritized_rows(read_jsonl(windows)))
    config = yaml.safe_load((root / "configs/corpus_model.yaml").read_text(encoding="utf-8"))
    target = output / "topic_inference"
    with (
        file_lock(target / ".topic-inference.lock"),
        file_lock(source_root / "data/cache/ollama-inference.lock", timeout=7200),
    ):
        model = inference_settings(root, config["primary_model"], target / "responses", config)
        if model.metadata["revision"] != config["primary_revision"]:
            raise ValueError("Unexpected local model revision")
        identity = {
            "input": sha256(windows),
            "configuration": config,
            "model": model.metadata,
            "options": model.options,
            "prompt": PROMPT,
            "schema": SCHEMA,
            "selection": "three_missing_categories_round_robin",
            "snapshot": sha256((snapshot or output / "snapshots/G2") / "manifest.json"),
        }
        manifest = target / "identity.json"
        if manifest.exists() and read_json(manifest) != identity:
            raise ValueError("Inference inputs changed; use an isolated topic run")
        atomic_json(manifest, identity)
        nodes = read_json((snapshot or output / "snapshots/G2") / "preview.json")["nodes"]
        names = {node["id"]: node["name"] for node in nodes}
        calls = 0
        for row in rows:
            checkpoint = target / "windows" / (row["chunk_id"] + ".json")
            if checkpoint.is_file():
                continue
            if calls >= budget:
                break
            payload = {
                "hints": [names[k] for k in row["related_entity_ids"] if k in names][:8],
                "passage": row["text"],
            }
            prompt = PROMPT + "\n" + json.dumps(payload, ensure_ascii=False)
            calls += 1
            for attempt in range(3):
                try:
                    result = model.generate(prompt, SCHEMA)
                    proposals = _aligned(json.loads(result["text"]), row["text"])
                    for proposal in proposals:
                        proposal["document_start"] = row["start"] + proposal.pop("offset")
                    state = {
                        "status": "returned",
                        "proposals": proposals,
                        "model": result["model"],
                        "attempts": attempt + 1,
                    }
                    break
                except ValueError as exc:
                    state = {"status": type(exc).__name__, "proposals": [], "attempts": attempt + 1}
                    break
                except requests.RequestException as exc:
                    state = {"status": type(exc).__name__, "proposals": [], "attempts": attempt + 1}
            atomic_json(checkpoint, state)
    files = sorted((target / "windows").glob("*.json"))
    statuses = [read_json(path) for path in files]
    summary = {
        "planned_windows": len(rows),
        "attempted_windows": len(files),
        "returned_windows": sum(row["status"] == "returned" for row in statuses),
        "source_aligned_unreviewed_proposals": sum(len(row["proposals"]) for row in statuses),
        "model_revision": model.metadata["revision"],
    }
    atomic_json(target / "summary.json", summary)
    return summary
