"""Full-corpus deterministic extraction plus bounded SLM validation."""

from collections import Counter
import logging
from random import Random

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, read_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import Dictionary, identifier, rule_relations
from vietmusicgraph.evaluation.extraction_benchmark import (
    build_silver,
    development_examples,
    heldout_variants,
    inference_settings,
    run_inference,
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
        )
        write_table(entities / filename, (r for r in spans if r["status"] == label), fields=columns)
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
    write_table(
        triples / "rejected_relations.csv",
        rejected,
        fields=("subject", "predicate", "object", "evidence", "reason", "chunk_id"),
    )
    write_table(
        triples / "unresolved_relations.csv",
        (r for r in rejected if r["reason"] == "unlinked_or_ambiguous"),
        fields=("subject", "predicate", "object", "evidence", "reason", "chunk_id"),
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


def run_extraction(root, output, model_config, *, selection=None, model_chunks=None, heldout=True):
    corpus = root / "data/canonical/corpus"
    raw = read_jsonl(corpus / "chunks.jsonl")
    dictionary = Dictionary(read_json(root / "data/snapshots/G0/preview.json"))
    spans, relations, rejected = {}, {}, []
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
    attempted = [] if not model else eligible[:limit]
    valid_records = 0
    model_positive = 0
    span_errors = Counter()
    for chunk in attempted:
        evidence = next(
            (row for row in rule_rows[chunk["chunk_id"]] if row["end"] - row["start"] <= 340), None
        )
        left = evidence["start"] if evidence else 0
        right = evidence["end"] if evidence else min(300, len(chunk["text"]))
        if not evidence and right < len(chunk["text"]):
            space = chunk["text"].rfind(" ", left, right)
            right = space if space > left else right
        fragment = {**chunk, "text": chunk["text"][left:right], "start": chunk["start"] + left}
        hints = [
            {k: m[k] for k in ("surface", "type")}
            for m in rule_spans[chunk["chunk_id"]]
            if m["entity_id"] and left <= m["start"] < m["end"] <= right
        ][:8]
        try:
            result = run_inference(model, dictionary, instructions, fragment["text"], hints=hints)
        except (requests.RequestException, ValueError) as exc:
            model_errors[type(exc).__name__] += 1
            continue
        record = {
            **result,
            "chunk_id": chunk["chunk_id"],
            "window_start": fragment["start"],
            "window_chars": len(fragment["text"]),
        }
        atomic_json(output / "model_corpus_predictions" / f"{chunk['chunk_id']}.json", record)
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
        rejected.extend(
            {**row, "chunk_id": chunk["chunk_id"]} for row in result.get("relation_rejections", [])
        )
    variants = []
    if heldout:
        refs, _ = build_silver(
            root, output / "silver_reference", read_json(root / "data/snapshots/G0/preview.json"), dictionary
        )
        variants = heldout_variants(root, output / "heldout_predictions", config, model, dictionary, refs)
    if model:
        try:
            model.unload()
        except requests.RequestException:
            pass
    unique_spans = list(spans.values())
    unique_relations = list(relations.values())
    stats = {
        "chunks_total": len(raw),
        "dictionary_chunks_processed": len(raw),
        "model_chunks_attempted": len(attempted),
        "model_schema_valid_chunks": valid_records,
        "slm_coverage_unit": "one evidence window of at most 340 characters per selected chunk",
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
        "rejected_relations": dict(Counter(r["reason"] for r in rejected)),
        "gold_available": False,
    }
    _write_outputs(output, unique_spans, unique_relations, rejected, stats, variants)
    atomic_json(output / "extraction_summary.json", stats)
    return stats
