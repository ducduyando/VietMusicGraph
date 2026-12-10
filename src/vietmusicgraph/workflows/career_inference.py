"""Run the pinned local model on topic windows, retaining unreviewed proposals."""

from collections import Counter
import json
import re
from itertools import zip_longest

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, file_lock, read_json, sha256
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings
from vietmusicgraph.enrichment.music_extraction import Dictionary, identifier
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.career_evidence import (
    NEGATED,
    artist_relations,
    clauses,
    management_mentions,
)
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_key
from vietmusicgraph.knowledge_graph.snapshot import export_run, read_preview, verify_run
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


def _hints(row, names):
    return [names[key] for key in row["related_entity_ids"] if key in names][:8]


def _carry_checkpoints(previous, target, rows, names, identity):
    old_target = previous / "topic_inference"
    old_manifest = read_json(old_target / "identity.json")
    old_windows = previous / "topic_extraction_windows.jsonl"
    old_snapshot = previous / "snapshots/G2"
    if old_manifest != {
        **identity,
        "input": sha256(old_windows),
        "snapshot": sha256(old_snapshot / "manifest.json"),
    }:
        raise ValueError("Prior checkpoint inputs or model configuration do not match")
    verify_run(old_snapshot)
    old_names = {node["id"]: node["name"] for node in read_json(old_snapshot / "preview.json")["nodes"]}
    old_rows = {row["chunk_id"]: row for row in read_jsonl(old_windows)}
    carried = 0
    for row in rows:
        filename = row["chunk_id"] + ".json"
        source = old_target / "windows" / filename
        destination = target / "windows" / filename
        old = old_rows.get(row["chunk_id"])
        fields = ("text", "document_id", "start", "end", "source_revision", "source_url")
        if (
            source.is_file()
            and not destination.exists()
            and old
            and all(old.get(key) == row.get(key) for key in fields)
            and _hints(old, old_names) == _hints(row, names)
        ):
            atomic_json(destination, read_json(source))
            carried += 1
    return carried


def infer_topic(root, source_root, output, budget, *, snapshot=None, previous=None):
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
        receipt = target / "checkpoint_transfer.json"
        if previous and not receipt.exists():
            carried = _carry_checkpoints(previous, target, rows, names, identity)
            atomic_json(
                receipt,
                {"checkpoint_input": sha256(previous / "topic_inference/identity.json"), "carried": carried},
            )
        calls = 0
        for row in rows:
            checkpoint = target / "windows" / (row["chunk_id"] + ".json")
            if checkpoint.is_file():
                continue
            if calls >= budget:
                break
            payload = {
                "hints": _hints(row, names),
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


def validate_proposal(proposal, window, dictionary, document):
    """Bind an exact Wikipedia span to an independently supported direction and event."""
    evidence = proposal["evidence"]
    offset = proposal["document_start"] - window["start"]
    if not evidence or offset < 0 or window["text"][offset : offset + len(evidence)] != evidence:
        return None, "source_span"
    relation = proposal["predicate"]
    if relation == "COACHED_BY":
        return None, "requires_competition_scope"
    subject = dictionary.resolve(proposal["subject"], "Artist", fuzzy=False)[0]
    object_kind = {
        "MANAGED_BY": "Organization",
        "SIGNED_TO_LABEL": "Organization",
        "MEMBER_OF": "Collective",
    }.get(relation, "Artist")
    target = dictionary.resolve(proposal["object"], object_kind, fuzzy=False)[0]
    if not subject or not target or subject == target:
        return None, "unlinked_or_ambiguous"
    absolute = proposal["document_start"]
    span_end = absolute + len(evidence.rstrip().rstrip(".!?;").rstrip())
    for start, end, clause in clauses(document):
        if start > absolute or end < span_end:
            continue
        artists = [
            span for span in dictionary.spans(clause) if span["type"] == "Artist" and span["entity_id"]
        ]
        candidates = artist_relations(clause, artists)
        if relation == "MANAGED_BY":
            candidates = (
                (artist, relation, dictionary.resolve(org, "Organization", fuzzy=False)[0], attrs)
                for artist, org, attrs in management_mentions(clause, artists)
            )
        if relation in {"SIGNED_TO_LABEL", "MEMBER_OF"}:
            connective = (
                r"(?:đã |chính thức )?ký hợp đồng (?:thu âm )?với hãng đĩa"
                if relation == "SIGNED_TO_LABEL"
                else r"(?:từng |hiện |chính thức )?(?:là|trở thành) thành viên (?:của )?(?:nhóm nhạc |ban nhạc )?"
            )
            attrs = (
                {"event_type": "signing", "contract_status": "unknown"}
                if relation == "SIGNED_TO_LABEL"
                else {}
            )
            candidates = (
                (left["entity_id"], relation, right["entity_id"], attrs)
                for left in artists
                for right in dictionary.spans(clause)
                if left["entity_id"] == subject
                and right["entity_id"] == target
                and left["end"] <= right["start"]
                and not NEGATED.search(match_key(clause))
                and re.fullmatch(connective, match_key(clause[left["end"] : right["start"]]))
            )
        proposed = relationship_key({"source": subject, "relation": relation, "target": target})
        for left, predicate, right, attrs in candidates:
            if (
                not right
                or relationship_key({"source": left, "relation": predicate, "target": right}) != proposed
            ):
                continue
            return (proposed, attrs, start, end, clause), None
    return None, "unsupported_semantics"


def integrate_topic_proposals(parent, output, source_root, *, supplement=None, code_commit=None):
    """Export a derived G2 while preserving the frozen input and all raw model checkpoints."""
    base = parent / "snapshots/G2"
    manifest = verify_run(base)
    history = read_preview(base / "preview.json")
    windows = parent / "topic_extraction_windows.jsonl"
    inference = parent / "topic_inference"
    identity = read_json(inference / "identity.json")
    if identity["input"] != sha256(windows) or identity["snapshot"] != sha256(base / "manifest.json"):
        raise ValueError("Topic inference provenance does not match the prepared graph")
    rows = {row["chunk_id"]: row for row in read_jsonl(windows)}
    documents = {}
    inputs = [source_root / "data/canonical/corpus/documents.jsonl"]
    if supplement:
        inputs.append(supplement / "documents.jsonl")
    for path in inputs:
        for document in read_jsonl(path):
            documents.setdefault(document["document_id"], document)
    dictionary = Dictionary(history)
    graph = RebuildGraph(output.name + "-g2")
    graph.nodes = {node["id"]: {**node, "run_id": graph.run_id} for node in history["nodes"]}
    graph.edges = {relationship_key(edge): {**edge, "run_id": graph.run_id} for edge in history["edges"]}
    scoped = {}
    for edge in graph.edges.values():
        if edge.get("event_type"):
            scoped.setdefault(
                (edge["source"], edge["relation"], edge["target"], edge["event_type"]), []
            ).append(edge)
    counts, added, receipts = Counter(), Counter(), {}
    with file_lock(output / ".career-relations.lock"):
        if (output / "snapshots/G2/manifest.json").exists():
            raise FileExistsError("Derived topic snapshot is immutable; choose a new output directory")
        for path in sorted((inference / "windows").glob("*.json")):
            window = rows.get(path.stem)
            if not window:
                raise ValueError("Unknown window in topic inference checkpoints")
            document = documents.get(window["document_id"])
            if (
                not document
                or document["source_revision"] != window["source_revision"]
                or document["revision_url"] != window["source_url"]
                or document["text"][window["start"] : window["end"]] != window["text"]
            ):
                raise ValueError("Prepared window does not match its frozen Wikipedia revision")
            checkpoint = read_json(path)
            receipts[path.stem] = sha256(path)
            for proposal in checkpoint["proposals"]:
                candidate, reason = validate_proposal(proposal, window, dictionary, document["text"])
                if reason:
                    counts[reason] += 1
                    continue
                (source, relation, target, scope), attrs, start, end, quote = candidate
                reference = f"{window['document_id']}:{start}:{end}"
                event = attrs.get("event_type")
                key = (source, relation, target, event)
                if event:
                    matches = [
                        edge
                        for edge in scoped.get(key, [])
                        if not attrs.get("event_year")
                        or edge.get("event_year") in (None, attrs["event_year"])
                    ]
                    if len(matches) > 1:
                        counts["ambiguous_event_scope"] += 1
                        continue
                    scope = matches[0]["relationship_scope"] if matches else identifier(reference, event)
                    attrs = {**attrs, "relationship_scope": scope}
                edge = graph.edges.get((source, relation, target, scope))
                comparable = [edge] if edge else []
                if not event and not edge:
                    comparable = [
                        row
                        for row in graph.edges.values()
                        if row["source"] == source and row["relation"] == relation and row["target"] == target
                    ]
                if any(
                    evidence["source_url"] == window["source_url"]
                    and (evidence["source_record"] == reference or quote.strip() in evidence["evidence"])
                    for row in comparable
                    for evidence in edge_evidence(row)
                ):
                    counts["duplicate_evidence"] += 1
                    continue
                if comparable and not edge:
                    counts["existing_pair_needs_scope"] += 1
                    continue
                result = graph.edge(
                    source,
                    relation,
                    target,
                    source_url=window["source_url"],
                    source_revision=window["source_revision"],
                    source_record=reference,
                    evidence=quote,
                    attribution_method="topic_slm_source_validated",
                    validation_status="source_supported_candidate",
                    storage_rights="CC-BY-SA_attribution_required",
                    evidence_origin="career_text",
                    section_id=window["section_id"],
                    **attrs,
                )
                counts["accepted_evidence"] += 1
                if not edge:
                    added[relation] += 1
                    if event:
                        scoped.setdefault(key, []).append(result)
        atomic_json(output / "inference_receipts.json", receipts)
        export_run(
            output / "snapshots/G2",
            {
                "run_id": graph.run_id,
                "baseline_run_id": history["run_id"],
                "nodes": list(graph.nodes.values()),
                "edges": list(graph.edges.values()),
            },
            configuration={
                "parent_sha256": identity["snapshot"],
                "windows_sha256": identity["input"],
                "inference_sha256": sha256(inference / "identity.json"),
                "checkpoints_sha256": sha256(output / "inference_receipts.json"),
                "model": identity["model"],
            },
            sources=[manifest["id"]],
            code_commit=code_commit,
            rights="Local snapshot with source-specific evidence rights",
            lifecycle="G2",
        )
        summary = {
            "snapshot": graph.run_id,
            "windows": len(receipts),
            "validation": dict(counts),
            "new_edges": dict(added),
            "graph": graph.metrics(),
        }
        atomic_json(output / "summary.json", summary)
    return summary
