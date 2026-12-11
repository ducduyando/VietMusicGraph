"""Run the pinned local model on topic windows, retaining unreviewed proposals."""

from collections import Counter, defaultdict
import json
import re
from itertools import combinations, zip_longest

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
    performance_credits,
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
        recovery_config = {**config, "generation_tokens": 896, "context_tokens": 3072, "timeout_seconds": 90}
        recovery_model = inference_settings(
            root, config["primary_model"], target / "responses", recovery_config
        )
        calls = 0
        for row in rows:
            checkpoint = target / "windows" / (row["chunk_id"] + ".json")
            prior = read_json(checkpoint) if checkpoint.is_file() else None
            retry = target / "retries" / checkpoint.name
            if prior and (prior["status"] != "JSONDecodeError" or retry.is_file()):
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
                    result = None
                    try:
                        if prior is None:
                            result = model.generate(prompt, SCHEMA)
                            parsed = json.loads(result["text"])
                    except json.JSONDecodeError:
                        failure = result["finish_reason"] or "unknown"
                    else:
                        failure = None
                    if prior is not None or failure is not None or result is None:
                        result = recovery_model.generate(
                            prompt
                            + "\nReturn compact JSON. Leave entities empty. Include at most two supported relations.",
                            SCHEMA,
                        )
                        parsed = json.loads(result["text"])
                    proposals = _aligned(parsed, row["text"])
                    for proposal in proposals:
                        proposal["document_start"] = row["start"] + proposal.pop("offset")
                    state = {
                        "status": "returned",
                        "proposals": proposals,
                        "model": result["model"],
                        "attempts": attempt + 1,
                        "generation_options": recovery_model.options if prior or failure else model.options,
                    }
                    break
                except ValueError as exc:
                    state = {"status": type(exc).__name__, "proposals": [], "attempts": attempt + 1}
                    break
                except requests.RequestException as exc:
                    state = {"status": type(exc).__name__, "proposals": [], "attempts": attempt + 1}
            atomic_json(retry if prior else checkpoint, state)
    files = sorted((target / "windows").glob("*.json"))
    statuses = [
        read_json(target / "retries" / path.name if (target / "retries" / path.name).is_file() else path)
        for path in files
    ]
    summary = {
        "planned_windows": len(rows),
        "attempted_windows": len(files),
        "returned_windows": sum(row["status"] == "returned" for row in statuses),
        "source_aligned_unreviewed_proposals": sum(len(row["proposals"]) for row in statuses),
        "model_revision": model.metadata["revision"],
    }
    atomic_json(target / "summary.json", summary)
    return summary


def _named_artist(surface, clause, dictionary, document_id):
    """Allow a new, revision-scoped artist only with an explicit musical role."""
    words = surface.split()
    if not (2 <= len(words) <= 5 and all(word[0].isupper() for word in words)):
        return None
    if dictionary.names.get(match_key(surface)):
        return None
    role = re.search(
        r"(?i:\b(?:ca sĩ|nhạc sĩ|nghệ sĩ|rapper|giọng ca)\s+)(?P<name>" + re.escape(surface) + r")(?!\w)",
        clause,
    )
    if role is None:
        return None
    start, end = role.span("name")
    return {
        "entity_id": "artist-candidate:" + identifier(document_id, match_key(surface)),
        "start": start,
        "end": end,
        "name": surface,
    }


def validate_proposal(proposal, window, dictionary, document):
    """Bind an exact Wikipedia span to an independently supported direction and event."""
    evidence = proposal["evidence"]
    offset = proposal["document_start"] - window["start"]
    if not evidence or offset < 0 or window["text"][offset : offset + len(evidence)] != evidence:
        return None, "source_span"
    relation = proposal["predicate"]
    if relation == "COACHED_BY":
        return None, "requires_competition_scope"
    subject, subject_options, subject_reason = dictionary.resolve(proposal["subject"], "Artist", fuzzy=False)
    object_kind = {
        "MANAGED_BY": "Organization",
        "SIGNED_TO_LABEL": "Organization",
        "MEMBER_OF": "Collective",
    }.get(relation, "Artist")
    target, options, target_reason = dictionary.resolve(proposal["object"], object_kind, fuzzy=False)
    if subject and subject == target:
        return None, "same_entity"
    new_org = subject and not target and not options and relation == "MANAGED_BY"
    artist_link = relation in {"PERFORMED_WITH", "WROTE_EXCLUSIVELY_FOR", "CO_FOUNDED_GROUP_WITH"}
    try_new_artist = artist_link and ((not subject and not subject_options) or (not target and not options))
    if (not subject or (not target and not new_org)) and not try_new_artist:
        return None, f"identity:{subject_reason}:{target_reason}"
    absolute = proposal["document_start"]
    span_end = absolute + len(evidence.rstrip().rstrip(".!?;").rstrip())
    for start, end, clause in clauses(document):
        if start > absolute or end < span_end:
            continue
        artists = [
            span for span in dictionary.spans(clause) if span["type"] == "Artist" and span["entity_id"]
        ]
        new_artists = {}
        left, right = subject, target
        if try_new_artist:
            for endpoint, value, alternatives in (
                ("subject", subject, subject_options),
                ("object", target, options),
            ):
                if value or alternatives:
                    continue
                found = _named_artist(proposal[endpoint], clause, dictionary, window["document_id"])
                if found:
                    artists.append(found)
                    new_artists[found["entity_id"]] = found["name"]
                    if endpoint == "subject":
                        left = found["entity_id"]
                    else:
                        right = found["entity_id"]
            if not left or not right or left == right:
                continue
            artists.sort(key=lambda span: span["start"])
        candidates = artist_relations(clause, artists)
        if relation == "PERFORMED_WITH":
            for title, performers in performance_credits(clause, artists):
                if {left, right} <= set(performers):
                    pair = relationship_key({"source": left, "relation": relation, "target": right})
                    return (
                        pair,
                        {
                            "performance_kind": "named_rendition",
                            "rendition_title": title,
                            "new_artists": new_artists,
                        },
                        start,
                        end,
                        clause,
                    ), None
        if relation == "MANAGED_BY":
            if new_org:
                for actor, org, attrs in management_mentions(clause, artists):
                    if (
                        actor == subject
                        and match_key(org) == match_key(proposal["object"])
                        and attrs["event_type"] != "departure"
                    ):
                        right = "organization:" + identifier(window["document_id"], match_key(org))
                        proposed = relationship_key({"source": left, "relation": relation, "target": right})
                        return (proposed, {**attrs, "new_organization": org}, start, end, clause), None
                continue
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
        proposed = relationship_key({"source": left, "relation": relation, "target": right})
        for candidate_left, predicate, candidate_right, attrs in candidates:
            if (
                not candidate_right
                or relationship_key(
                    {"source": candidate_left, "relation": predicate, "target": candidate_right}
                )
                != proposed
            ):
                continue
            return (proposed, {**attrs, "new_artists": new_artists}, start, end, clause), None
    if try_new_artist:
        return None, f"identity:{subject_reason}:{target_reason}"
    return None, "unsupported_semantics"


def _same_source_evidence(row, url, reference, quote):
    return any(
        evidence["source_url"] == url
        and (
            evidence["source_record"] == reference
            or quote.strip() in evidence["evidence"]
            or evidence["evidence"].strip() in quote
        )
        for evidence in edge_evidence(row)
    )


def _recording_credits(graph, documents, dictionary, extraction):
    """Reuse verified worker passages without equating two releases by song title."""
    path = extraction / "relation_extraction/extracted_relations.jsonl"
    counts = Counter()
    observed = set()
    for row in read_jsonl(path):
        counts["validated_rows"] += 1
        if row["predicate"] not in {"PERFORMED", "FEATURED_ON"}:
            continue
        counts["performance_credit_rows"] += 1
        doc = documents.get(row["document_id"])
        if (
            not doc
            or doc["revision_url"] != row["source_url"]
            or doc["text"][row["start"] : row["end"]] != row["evidence"]
        ):
            counts["credit_source_mismatch"] += 1
            continue
        for start, end, clause in clauses(doc["text"]):
            if start >= row["end"] or end <= row["start"]:
                continue
            artists = [
                span for span in dictionary.spans(clause) if span["type"] == "Artist" and span["entity_id"]
            ]
            for title, lineup in performance_credits(clause, artists):
                if match_key(title) != match_key(row["object"]):
                    continue
                reference = f"{doc['document_id']}:{start}:{end}"
                scope = identifier(reference, match_key(title))
                for source, target in combinations(sorted(lineup), 2):
                    observation = (source, target, scope)
                    if observation in observed:
                        continue
                    observed.add(observation)
                    if any(
                        edge["relation"] == "PERFORMED_WITH"
                        and sorted((edge["source"], edge["target"])) == [source, target]
                        and _same_source_evidence(edge, doc["revision_url"], reference, clause)
                        for edge in graph.edges.values()
                    ):
                        counts["duplicate_evidence"] += 1
                        continue
                    graph.edge(
                        source,
                        "PERFORMED_WITH",
                        target,
                        source_url=doc["revision_url"],
                        source_record=reference,
                        source_revision=doc["source_revision"],
                        evidence=clause,
                        attribution_method="corpus_credit_lineup_validated",
                        validation_status="source_supported_candidate",
                        storage_rights="CC-BY-SA_attribution_required",
                        evidence_origin="career_text",
                        performance_kind="named_rendition",
                        rendition_title=title,
                        relationship_scope=scope,
                    )
                    counts["new_performance_edges"] += 1
    coverage = read_json(extraction / "extraction_summary.json")
    return {
        "counts": dict(counts),
        "coverage": {
            key: coverage[key]
            for key in (
                "model_windows_planned",
                "model_windows_returned",
                "model_valid_windows",
                "model_unique_characters_schema_valid",
                "corpus_unique_characters",
            )
        },
        "relation_input_sha256": sha256(path),
    }


def integrate_topic_proposals(
    parent, output, source_root, *, supplement=None, general=None, code_commit=None
):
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
    details = defaultdict(Counter)
    with file_lock(output / ".career-relations.lock"):
        if (output / "snapshots/G2/manifest.json").exists():
            raise FileExistsError("Derived topic snapshot is immutable; choose a new output directory")
        general_receipt = _recording_credits(graph, documents, dictionary, general) if general else None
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
            retry = inference / "retries" / path.name
            checkpoint = read_json(retry if retry.is_file() else path)
            receipts[path.stem] = (
                {"original": sha256(path), "retry": sha256(retry)} if retry.is_file() else sha256(path)
            )
            for proposal in checkpoint["proposals"]:
                candidate, reason = validate_proposal(proposal, window, dictionary, document["text"])
                if reason:
                    details[proposal["predicate"]][reason] += 1
                    counts["unlinked_or_ambiguous" if reason.startswith("identity:") else reason] += 1
                    continue
                (source, relation, target, scope), attrs, start, end, quote = candidate
                reference = f"{window['document_id']}:{start}:{end}"
                for artist_id, name in attrs.pop("new_artists", {}).items():
                    graph.node(
                        "Artist",
                        artist_id,
                        name,
                        identity_basis="source_revision_explicit_artist_role",
                        source_urls=[window["source_url"]],
                    )
                organization = attrs.pop("new_organization", None)
                if organization:
                    graph.node(
                        "Organization",
                        target,
                        organization,
                        organization_roles=["artist_management"],
                        identity_basis="source_revision_explicit_management_role",
                        source_urls=[window["source_url"]],
                    )
                if attrs.get("rendition_title"):
                    scope = identifier(reference, match_key(attrs["rendition_title"]))
                    attrs["relationship_scope"] = scope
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
                        if relationship_key(row)[:3] == (source, relation, target)
                    ]
                if any(
                    _same_source_evidence(row, window["source_url"], reference, quote) for row in comparable
                ):
                    counts["duplicate_evidence"] += 1
                    details[relation]["duplicate_evidence"] += 1
                    continue
                if comparable and not edge and not scope:
                    counts["existing_pair_needs_scope"] += 1
                    details[relation]["existing_pair_needs_scope"] += 1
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
                details[relation]["accepted_evidence"] += 1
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
                "general_extraction": general_receipt,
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
            "validation_by_relation": {k: dict(v) for k, v in sorted(details.items())},
            "general_extraction": general_receipt,
            "new_edges": dict(added),
            "graph": graph.metrics(),
        }
        atomic_json(output / "summary.json", summary)
    return summary
