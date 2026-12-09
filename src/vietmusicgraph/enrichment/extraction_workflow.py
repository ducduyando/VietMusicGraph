"""Full-corpus deterministic extraction plus bounded SLM validation."""

from collections import Counter
import logging
import json
from random import Random

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import (
    Dictionary,
    assess_model_relations,
    candidate_entity_id,
    identifier,
    rule_relations,
)
from vietmusicgraph.evaluation.extraction_benchmark import (
    build_silver,
    development_examples,
    heldout_variants,
    inference_settings,
    run_inference,
)
from vietmusicgraph.preprocessing.extraction_windows import (
    covered_characters,
    covered_intervals,
    extraction_windows,
    fully_covered,
)
from vietmusicgraph.workflows.research_inputs import read_jsonl

LOG = logging.getLogger(__name__)


def _offsets(mention, chunk):
    start, end = mention["start"] + chunk["start"], mention["end"] + chunk["start"]
    return start, end


def _mentions(mentions, chunk, method, model=None):
    result = []
    for mention in mentions:
        start, end = _offsets(mention, chunk)
        result.append(
            {
                **mention,
                "start": start,
                "end": end,
                "mention_id": identifier(chunk["document_id"], start, end, mention["type"]),
                "document_id": chunk["document_id"],
                "chunk_id": chunk["chunk_id"],
                "method": method,
                "model": model,
                "source_url": chunk["source_url"],
                "source_rights": chunk["source_rights"],
            }
        )
    return result


def _relations(rows, chunk, model=None):
    result = []
    for row in rows:
        start, end = _offsets(row, chunk)
        row_id = identifier(
            chunk["document_id"], start, end, row["subject_id"], row["predicate"], row["object_id"]
        )
        result.append(
            {
                **row,
                "start": start,
                "end": end,
                "candidate_id": row_id,
                "document_id": chunk["document_id"],
                "chunk_id": chunk["chunk_id"],
                "source_url": chunk["source_url"],
                "source_rights": chunk["source_rights"],
                "method": row["method"],
                "model": model,
                "validation_status": "source_supported_candidate",
                "experimental_eligibility": "strict",
                "confidence": None,
            }
        )
    return result


def _fragments(chunks, rule_rows, config):
    seen = set()
    for chunk in chunks:
        if "window_chars" in config:
            candidates = extraction_windows(
                chunk, max_chars=config["window_chars"], overlap=config["window_overlap"]
            )
        else:
            evidence = next(
                (row for row in rule_rows[chunk["chunk_id"]] if row["end"] - row["start"] <= 340), None
            )
            left = evidence["start"] if evidence else 0
            right = evidence["end"] if evidence else min(300, len(chunk["text"]))
            if not evidence and right < len(chunk["text"]):
                space = chunk["text"].rfind(" ", left, right)
                right = space if space > left else right
            candidates = ({**chunk, "text": chunk["text"][left:right], "start": chunk["start"] + left},)
        for fragment in candidates:
            marker = (fragment["document_id"], fragment["start"], len(fragment["text"]))
            if marker not in seen:
                seen.add(marker)
                yield fragment


def _write_outputs(out, spans, relations, rejected, stats, variants):
    entities, triples = out / "entity_extraction", out / "relation_extraction"
    jsonl(entities / "entity_predictions.jsonl", spans)
    jsonl(entities / "linked_entities.jsonl", (m for m in spans if m["entity_id"]))
    for label, filename in (
        ("ambiguous", "ambiguous_entities.csv"),
        ("new_candidate", "new_entity_candidates.csv"),
    ):
        columns = (
            "mention_id",
            "document_id",
            "chunk_id",
            "surface",
            "type",
            "entity_id",
            "candidate_ids",
            "linking_method",
            "status",
            "start",
            "end",
            "source_url",
            "method",
            "model",
            "candidate_entity_id",
            "source_rights",
        )
        write_table(
            entities / filename,
            ({key: r.get(key) for key in columns} for r in spans if r["status"] == label),
            fields=columns,
        )
    write_table(
        entities / "entity_type_distribution.csv",
        [{"type": key, "count": count} for key, count in stats["entity_types"].items()],
    )
    write_table(
        entities / "entity_linking_summary.csv",
        [{"status": key, "count": count} for key, count in stats["entity_linking"].items()],
    )
    write_table(entities / "method_comparison.csv", variants)
    write_table(
        entities / "error_analysis.csv",
        [{"reason": k, "count": v} for k, v in stats["model_span_rejections"].items()],
        fields=("reason", "count"),
    )
    atomic_json(entities / "evaluation_metrics.json", {"coverage": stats, "heldout": variants})
    jsonl(triples / "extracted_relations.jsonl", relations)
    write_table(triples / "accepted_relation_candidates.csv", relations)
    rejection_columns = ("subject", "predicate", "object", "evidence", "reason", "chunk_id")
    rejected_rows = [{key: row.get(key) for key in rejection_columns} for row in rejected]
    write_table(
        triples / "rejected_relations.csv",
        rejected_rows,
        fields=rejection_columns,
    )
    write_table(
        triples / "unresolved_relations.csv",
        (
            r
            for r in rejected_rows
            if r["reason"] in {"unlinked_or_ambiguous", "unsupported_relation_semantics"}
        ),
        fields=rejection_columns,
    )
    write_table(
        triples / "evidence_validation.csv",
        (
            {
                "candidate_id": r["candidate_id"],
                "document_id": r["document_id"],
                "start": r["start"],
                "end": r["end"],
                "source_url": r["source_url"],
                "guard": r["method"],
            }
            for r in relations
        ),
    )
    write_table(
        triples / "relation_type_distribution.csv",
        [{"type": k, "count": v} for k, v in stats["relation_types"].items()],
    )
    write_table(triples / "method_comparison.csv", variants)
    write_table(
        triples / "error_analysis.csv",
        [{"reason": k, "count": v} for k, v in stats["rejected_relations"].items()],
        fields=("reason", "count"),
    )
    atomic_json(triples / "evaluation_metrics.json", {"coverage": stats, "heldout": variants})


def run_extraction(
    root,
    output,
    model_config,
    *,
    selection=None,
    model_chunks=None,
    heldout=True,
    protocol="joint",
    new_window_budget=None,
):
    corpus = root / "data/canonical/corpus"
    raw = read_jsonl(corpus / "chunks.jsonl")
    dictionary = Dictionary(read_json(root / "data/snapshots/G0/preview.json"))
    spans, relations, uncertain, rejected = {}, {}, {}, []
    rule_spans, rule_rows = {}, {}
    for chunk in raw:
        keys = dictionary.spans(chunk["text"])
        proposals = rule_relations(chunk["text"], keys)
        rule_spans[chunk["chunk_id"]] = keys
        rule_rows[chunk["chunk_id"]] = proposals
        for item in _mentions(keys, chunk, "dictionary"):
            spans.setdefault(item["mention_id"], item)
        for item in _relations(proposals, chunk):
            relations.setdefault(item["candidate_id"], item)
    instructions = development_examples(root)
    config = yaml.safe_load(model_config.read_text(encoding="utf-8"))
    model = None
    model_errors = Counter()
    if selection and selection.get("selected"):
        try:
            model = inference_settings(
                root, selection["selected"]["model"], root / "data/cache/model_responses", config
            )
            if model.metadata["revision"] != selection["selected"]["revision"]:
                raise ValueError("Selected model revision changed")
        except (requests.RequestException, ValueError, KeyError) as exc:
            LOG.warning("Selected SLM unavailable (%s)", type(exc).__name__)
            model_errors[type(exc).__name__] += 1
            model = None
    eligible = list(raw)
    Random(config["seed"]).shuffle(eligible)
    eligible.sort(
        key=lambda c: (
            not bool(rule_rows[c["chunk_id"]]),
            -sum(bool(m["entity_id"]) for m in rule_spans[c["chunk_id"]]),
        )
    )
    limit = config["corpus_model_chunks"] if model_chunks is None else model_chunks
    selected = [] if not model else eligible[:limit]
    fragments = list(_fragments(selected, rule_rows, config))
    originals = {chunk["chunk_id"]: chunk for chunk in selected}
    valid_records = 0
    model_positive = 0
    span_errors = Counter()
    valid_fragments, returned_fragments = [], []
    new_calls = 0
    retry_path = output / "window_retry_state.json"
    failures = read_json(retry_path) if config.get("keep_resident") and retry_path.is_file() else {}
    for fragment in fragments:
        chunk = originals[fragment["chunk_id"]]
        left = fragment["start"] - chunk["start"]
        right = left + len(fragment["text"])
        hints = [
            {k: m[k] for k in ("surface", "type")}
            for m in rule_spans[chunk["chunk_id"]]
            if m["entity_id"] and left <= m["start"] < m["end"] <= right
        ][:8]
        window_id = identifier(
            model.metadata["revision"],
            model.options,
            instructions,
            fragment["text"],
            fragment["document_id"],
            fragment["start"],
            hints,
            protocol,
            "window-evidence-v1",
        )
        checkpoint = output / "model_corpus_predictions" / f"{window_id}.json"
        if checkpoint.is_file():
            result = read_json(checkpoint)
        else:
            if failures.get(window_id, {}).get("attempts", 0) >= 3 or new_calls >= (
                new_window_budget or config.get("new_windows_per_run", len(fragments))
            ):
                continue
            new_calls += 1
            try:
                result = run_inference(
                    model,
                    dictionary,
                    instructions,
                    fragment["text"],
                    hints=hints,
                    document_id=fragment["document_id"],
                    protocol=protocol,
                )
            except (requests.RequestException, ValueError) as exc:
                model_errors[type(exc).__name__] += 1
                if config.get("keep_resident"):
                    attempts = failures.get(window_id, {}).get("attempts", 0)
                    failures[window_id] = {"attempts": attempts + 1, "last_error": type(exc).__name__}
                    atomic_json(retry_path, failures)
                continue
            atomic_json(
                checkpoint,
                {
                    **result,
                    "chunk_id": fragment["chunk_id"],
                    "window_start": fragment["start"],
                    "window_chars": len(fragment["text"]),
                },
            )
        returned_fragments.append(fragment)
        if result["schema_valid"]:
            valid_fragments.append(fragment)
        valid_records += int(result["schema_valid"])
        model_positive += len(result["spans"])
        span_errors.update(result.get("span_errors", {}))
        for item in _mentions(result["spans"], fragment, "slm_conditioned", model.metadata):
            previous = spans.get(item["mention_id"])
            if previous:
                previous["confirmed_by_model"] = model.metadata
            else:
                spans[item["mention_id"]] = item
        for item in _relations(result.get("relations", []), fragment, model.metadata):
            previous = relations.get(item["candidate_id"])
            if previous:
                previous["confirmed_by_model"] = model.metadata
            else:
                relations[item["candidate_id"]] = item
        proposals = (row["proposal"] for row in result.get("relation_rejections", []) if row.get("proposal"))
        for item in _relations(proposals, fragment, model.metadata):
            uncertain[item["candidate_id"]] = {
                **item,
                "validation_status": "inferred_candidate",
                "experimental_eligibility": "working_only",
            }
        rejected.extend(
            {**row, "chunk_id": chunk["chunk_id"]} for row in result.get("relation_rejections", [])
        )
    variants = []
    if heldout:
        refs, _ = build_silver(
            root, output / "silver_reference", read_json(root / "data/snapshots/G0/preview.json"), dictionary
        )
        variants = heldout_variants(root, output / "heldout_predictions", config, model, dictionary, refs)
    if model and not config.get("keep_resident"):
        try:
            model.unload()
        except requests.RequestException:
            pass
    unique_spans = list(spans.values())
    unique_relations = list(relations.values())
    intervals = covered_intervals(valid_fragments)
    original_characters = covered_characters(raw)
    valid_characters = covered_characters(valid_fragments)
    stats = {
        "chunks_total": len(raw),
        "dictionary_chunks_processed": len(raw),
        "model_chunks_attempted": len(selected),
        "model_schema_valid_chunks": len({row["chunk_id"] for row in valid_fragments}),
        "model_windows_planned": len(fragments),
        "model_windows_returned": len(returned_fragments),
        "model_valid_windows": valid_records,
        "model_documents_returned": len({row["document_id"] for row in returned_fragments}),
        "model_partially_or_fully_processed_chunks": len({row["chunk_id"] for row in returned_fragments}),
        "model_fully_processed_chunks": sum(fully_covered(chunk, intervals) for chunk in raw),
        "model_fully_processed_documents": sum(
            all(
                any(left <= start and end <= right for left, right in intervals.get(document, ()))
                for start, end in spans
            )
            for document, spans in covered_intervals(raw).items()
        ),
        "model_windows_remaining": len(fragments) - len(returned_fragments),
        "model_terminal_transport_failures": sum(row["attempts"] >= 3 for row in failures.values()),
        "model_windows_with_transport_failures": len(failures),
        "model_transport_retries": sum(row["attempts"] > 1 for row in failures.values()),
        "model_unique_characters_returned": covered_characters(returned_fragments),
        "model_unique_characters_schema_valid": valid_characters,
        "corpus_unique_characters": original_characters,
        "eligible_unique_characters": covered_characters(selected),
        "remaining_schema_valid_characters": original_characters - valid_characters,
        "model_protocol": protocol if model else None,
        "slm_coverage_unit": "sentence windows with source offsets"
        if "window_chars" in config
        else "legacy single window",
        "model_raw_aligned_spans": model_positive,
        "model_errors": dict(model_errors),
        "model_span_rejections": dict(span_errors),
        "entities": len(unique_spans),
        "entity_types": dict(Counter(m["type"] or "unresolved" for m in unique_spans)),
        "entity_linking": dict(Counter(m["status"] for m in unique_spans)),
        "validated_relation_evidence_rows": len(unique_relations),
        "relationship_triples": len(
            {(r["subject_id"], r["predicate"], r["object_id"]) for r in unique_relations}
        ),
        "relation_types": dict(Counter(r["predicate"] for r in unique_relations)),
        "relation_origins": dict(
            Counter(
                "corroborated" if r.get("confirmed_by_model") else r.get("candidate_origin", "rule_supported")
                for r in unique_relations
            )
        ),
        "rejected_relations": dict(Counter(r["reason"] for r in rejected)),
        "gold_available": False,
    }
    _write_outputs(output, unique_spans, unique_relations, rejected, stats, variants)
    jsonl(
        output / "relation_extraction/candidate_relations.jsonl",
        (
            *unique_relations,
            *(r for key, r in uncertain.items() if key not in relations),
        ),
    )
    atomic_json(output / "extraction_summary.json", stats)
    return stats


def replay_evidence(root, source, output, *, recover_spans=False):
    """Revalidate a completed window subset without calling or rewriting the model."""
    original = read_json(source / "extraction_summary.json")
    corpus = root / "data/canonical/corpus"
    documents = {doc["document_id"]: doc for doc in read_jsonl(corpus / "documents.jsonl")}
    chunks = {row["chunk_id"]: row for row in read_jsonl(corpus / "chunks.jsonl")}
    dictionary = Dictionary(read_json(root / "data/snapshots/G0/preview.json"))
    originals = read_jsonl(source / "relation_extraction/candidate_relations.jsonl")
    proposals = {row["candidate_id"]: row for row in originals}
    mentions = read_jsonl(source / "entity_extraction/entity_predictions.jsonl")
    mention_ids = {row["mention_id"] for row in mentions}
    aligned = 0
    added = set()
    checkpoints = sorted((source / "model_corpus_predictions").glob("*.json"))
    if len(checkpoints) != original["model_windows_returned"]:
        raise ValueError("Checkpoint count differs from the completed extraction summary")
    for path in checkpoints:
        prediction = read_json(path)
        if not prediction["schema_valid"]:
            continue
        chunk = chunks[prediction["chunk_id"]]
        start = prediction["window_start"]
        end = start + prediction["window_chars"]
        left, right = start - chunk["start"], end - chunk["start"]
        if left < 0 or right > len(chunk["text"]):
            raise ValueError("Window offsets do not belong to the checkpoint's original chunk")
        text = documents[chunk["document_id"]]["text"][start:end]
        if text != chunk["text"][left:right]:
            raise ValueError("Checkpoint window offsets do not match the frozen corpus")
        known = dictionary.spans(text)
        aligned_spans = prediction["spans"]
        if recover_spans:
            retained = {(row["start"], row["end"], row["type"]) for row in aligned_spans}
            linked = [row["entity_id"] for row in known if row["entity_id"]]
            candidates, _ = dictionary.model_spans(
                text,
                json.loads(prediction["text"])["entities"],
                linked,
                source_quotes=prediction.get("raw_relations", ()),
            )
            recovered = [row for row in candidates if (row["start"], row["end"], row["type"]) not in retained]
            for row in recovered:
                if row["status"] == "new_candidate":
                    row["candidate_entity_id"] = candidate_entity_id(
                        chunk["document_id"], row["type"], row["surface"]
                    )
            for item in _mentions(
                recovered, {**chunk, "start": start}, "slm_quote_aligned_replay", prediction.get("model")
            ):
                if item["mention_id"] not in mention_ids:
                    mention_ids.add(item["mention_id"])
                    mentions.append(item)
                    aligned += 1
            aligned_spans = [*aligned_spans, *recovered]
        union = {(row["start"], row["end"], row["type"]): row for row in (*known, *aligned_spans)}
        validated, _ = assess_model_relations(
            text, prediction.get("raw_relations", ()), union.values(), rule_relations(text, known)
        )
        for row in _relations(validated, {**chunk, "start": start}, prediction.get("model")):
            previous = proposals.get(row["candidate_id"])
            if previous is None or previous.get("semantic_reason"):
                added.add(row["candidate_id"])
                proposals[row["candidate_id"]] = row
    accepted = [r for r in proposals.values() if not r.get("semantic_reason")]
    jsonl(output / "relation_extraction/candidate_relations.jsonl", proposals.values())
    jsonl(output / "entity_extraction/entity_predictions.jsonl", mentions)
    result = {
        **original,
        "status": "PASS",
        "additional_validated_rows": len(added),
        "validated_relation_evidence_rows": len(accepted),
        "relation_origins": dict(Counter(row.get("candidate_origin", "rule_supported") for row in accepted)),
        "replay_source": source.relative_to(root).as_posix(),
        "source_summary_sha256": sha256(source / "extraction_summary.json"),
        "checkpoint_count": len(checkpoints),
        "corpus_manifest_sha256": sha256(corpus / "manifest.json"),
    }
    if recover_spans:
        result["new_quote_anchored_mentions"] = aligned
    atomic_json(output / "extraction_summary.json", result)
    return result


def consolidate_evidence(root, sources, output):
    """Freeze candidate inputs for the graph builder's independent source and semantic checks."""
    candidates, mentions, receipts = {}, {}, []
    corpus_hash = sha256(root / "data/canonical/corpus/manifest.json")
    for source in sources:
        summary = source / "extraction_summary.json"
        relations = source / "relation_extraction/candidate_relations.jsonl"
        entities = source / "entity_extraction/entity_predictions.jsonl"
        paths = (summary, relations, entities)
        before = [sha256(path) for path in paths]
        metrics = read_json(summary)
        if metrics.get("corpus_manifest_sha256", corpus_hash) != corpus_hash:
            raise ValueError("Candidate inputs refer to a different corpus")
        for row in read_jsonl(relations):
            key = row["candidate_id"]
            previous = candidates.get(key)
            origins = ([] if previous is None else previous["extraction_origins"]) + [
                {
                    field: row.get(field)
                    for field in ("method", "model", "confirmed_by_model", "candidate_origin")
                }
            ]
            selected = (
                row
                if previous is None or previous.get("semantic_reason") and not row.get("semantic_reason")
                else previous
            )
            candidates[key] = {**selected, "extraction_origins": origins}
        for row in read_jsonl(entities):
            mentions.setdefault(row["mention_id"], row)
        if before != [sha256(path) for path in paths]:
            raise ValueError(
                "Extraction outputs changed during consolidation. Retry after the batch commits."
            )
        receipts.append(
            {
                "source": source.relative_to(root).as_posix(),
                "sha256": dict(zip((p.name for p in paths), before, strict=True)),
                "returned_windows": metrics["model_windows_returned"],
                "valid_windows": metrics["model_valid_windows"],
            }
        )
    result = {
        "status": "PASS",
        "sources": receipts,
        "corpus_manifest_sha256": corpus_hash,
        "model_windows_returned": sum(row["returned_windows"] for row in receipts),
        "candidate_evidence_rows": len(candidates),
        "entity_mentions": len(mentions),
    }
    manifest = output / "extraction_summary.json"
    if manifest.exists() and read_json(manifest) != result:
        raise ValueError("Consolidation inputs changed. Use a new immutable graph run ID.")
    jsonl(output / "relation_extraction/candidate_relations.jsonl", candidates.values())
    jsonl(output / "entity_extraction/entity_predictions.jsonl", mentions.values())
    atomic_json(manifest, result)
    return result
