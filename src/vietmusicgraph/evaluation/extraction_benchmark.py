"""Silver annotation construction and bounded, checkpointed SLM experiments."""

from collections import defaultdict
from hashlib import sha256
import json
from random import Random
from statistics import mean, median

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, read_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import (
    Dictionary,
    candidate_entity_id,
    SEMANTIC,
    assess_model_relations,
    rule_relations,
    silver_relations,
)
from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA
from vietmusicgraph.models.ollama_runtime import LocalModel
from vietmusicgraph.workflows.research_inputs import read_jsonl


def _object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


STRING = {"type": "string"}
ENTITY_SCHEMA = _object({"surface": STRING, "type": {"type": "string", "enum": list(NODE_TYPES)}})
RELATION_SCHEMA = _object(
    {
        "subject": STRING,
        "predicate": {"type": "string", "enum": list(SEMANTIC)},
        "object": STRING,
        "evidence": STRING,
    }
)
OUTPUT = _object(
    {
        "entities": {"type": "array", "items": ENTITY_SCHEMA, "maxItems": 12},
        "relations": {"type": "array", "items": RELATION_SCHEMA, "maxItems": 6},
    }
)
ENTITY_OUTPUT = _object({"entities": OUTPUT["properties"]["entities"]})
RELATION_OUTPUT = _object({"relations": OUTPUT["properties"]["relations"]})


def _valid(value, schema):
    kind = schema["type"]
    if kind == "string":
        return isinstance(value, str) and ("enum" not in schema or value in schema["enum"])
    if kind == "array":
        return (
            isinstance(value, list)
            and len(value) <= schema["maxItems"]
            and all(_valid(item, schema["items"]) for item in value)
        )
    return (
        isinstance(value, dict)
        and value.keys() == schema["properties"].keys()
        and all(_valid(value[key], child) for key, child in schema["properties"].items())
    )


def development_examples(root):
    return (
        (root / "prompts/entity_extraction/music_entities.md").read_text(encoding="utf-8").strip()
        + "\n"
        + (root / "prompts/relation_extraction/music_relations.md").read_text(encoding="utf-8").strip()
    )


def inference_settings(root, model, cache, config):
    return LocalModel(
        config["endpoint"],
        model,
        cache,
        seed=config["seed"],
        context=config["context_tokens"],
        tokens=config["generation_tokens"],
        timeout=config["timeout_seconds"],
        thinking=False if model in config.get("disable_thinking", ()) else None,
    )


def prompt_for(instructions, text, *, examples=(), hints=()):
    shapes = "; ".join(
        f"{label}={','.join(kinds)}→{target}"
        for label, (kinds, target) in SCHEMA.items()
        if label in SEMANTIC
    )
    payload = json.dumps(
        {"vi_examples": examples, "entity_candidates": hints, "passage": text}, ensure_ascii=False
    )
    return f"{instructions}\nQuan hệ hợp lệ theo schema: {shapes}.\nTrả đúng dạng JSON entities (surface,type), relations (subject,predicate,object,evidence).\n{payload}"


def _protocol_response(model, instructions, text, protocol, examples, hints):
    if protocol == "separate_ner_re":
        first = model.generate(
            "Liệt kê tên thực thể tiếng Việt đúng nguyên văn, phân loại người, bài hát, album, nhóm, cuộc thi hoặc thể loại.\n"
            + text,
            ENTITY_OUTPUT,
        )
        try:
            entities = json.loads(first["text"])
        except (ValueError, TypeError):
            return first
        if not _valid(entities, ENTITY_OUTPUT):
            return first
        second = model.generate(
            prompt_for(
                "Chỉ tìm quan hệ được câu văn khẳng định rõ. Chép nguyên văn câu bằng chứng.",
                text,
                hints=entities["entities"],
            ),
            RELATION_OUTPUT,
        )
        try:
            relations = json.loads(second["text"])
        except (ValueError, TypeError):
            relations = {}
        return {
            **second,
            "text": json.dumps(
                {**entities, **(relations if isinstance(relations, dict) else {})}, ensure_ascii=False
            ),
            "latency_seconds": first["latency_seconds"] + second["latency_seconds"],
            "decode_seconds": first["decode_seconds"] + second["decode_seconds"],
            "output_tokens": (first["output_tokens"] or 0) + (second["output_tokens"] or 0),
            "finish_reason": "length"
            if "length" in (first["finish_reason"], second["finish_reason"])
            else second["finish_reason"],
        }
    if protocol == "candidate_assisted":
        instructions = (
            "Tìm tên thực thể xuất hiện đúng nguyên văn, kể cả tên ngoài danh sách gợi ý. Trích tối đa ba quan hệ "
            "được câu văn khẳng định và ghi nguyên văn bằng chứng. Không suy đoán từ việc hai tên đứng gần nhau."
        )
    return model.generate(prompt_for(instructions, text, examples=examples, hints=hints), OUTPUT)


def run_inference(
    model, dictionary, instructions, text, *, examples=(), hints=(), document_id=None, protocol="joint"
):
    response = _protocol_response(model, instructions, text, protocol, examples, hints)
    try:
        parsed = json.loads(response["text"])
    except (ValueError, TypeError):
        return {**response, "json_valid": False, "schema_valid": False, "spans": [], "relations": []}
    if not _valid(parsed, OUTPUT):
        return {**response, "json_valid": True, "schema_valid": False, "spans": [], "relations": []}
    raw_mentions = dictionary.spans(text)
    context = [m["entity_id"] for m in raw_mentions if m["entity_id"]]
    spans, errors = dictionary.model_spans(text, parsed["entities"], context)
    if document_id:
        for mention in spans:
            if mention["status"] == "new_candidate":
                mention["candidate_entity_id"] = candidate_entity_id(
                    document_id, mention["type"], mention["surface"]
                )
    union = sorted(
        {(m["start"], m["end"], m["type"]): m for m in raw_mentions + spans}.values(),
        key=lambda m: m["start"],
    )
    rule_rows = rule_relations(text, raw_mentions)
    relations, rejections = assess_model_relations(text, parsed["relations"], union, rule_rows)
    return {
        **response,
        "json_valid": True,
        "schema_valid": True,
        "spans": spans,
        "span_errors": errors,
        "predicted_mentions": len(parsed["entities"]),
        "predicted_relations": len(parsed["relations"]),
        "raw_relations": parsed["relations"],
        "relations": relations,
        "relation_rejections": rejections,
    }


def _span_key(row):
    return row["start"], row["end"], row["type"]


def _edge_key(row):
    return row["subject_id"], row["predicate"], row["object_id"]


def measure(predictions, references):
    entity_expected = relation_expected = entity_agree = relation_agree = link_expected = link_agree = 0
    mention_total = mention_valid = relation_total = evidence_valid = 0
    for index, prediction in predictions.items():
        reference = references[index]
        expected = {_span_key(m): m for m in reference["entities"]}
        predicted = {_span_key(m): m for m in prediction.get("spans", [])}
        e_matching = expected.keys() & predicted.keys()
        entity_expected += len(expected)
        entity_agree += len(e_matching)
        link_expected += sum(bool(expected[key]["entity_id"]) for key in e_matching)
        link_agree += sum(
            bool(expected[key]["entity_id"]) and expected[key]["entity_id"] == predicted[key].get("entity_id")
            for key in e_matching
        )
        rel = {_edge_key(r) for r in reference["relations"]}
        relation_expected += len(rel)
        relation_agree += len(rel & {_edge_key(r) for r in prediction.get("relations", [])})
        mention_total += prediction.get("predicted_mentions", len(predicted))
        mention_valid += len(predicted)
        relation_total += prediction.get("predicted_relations", len(prediction.get("relations", [])))
        evidence_valid += len(prediction.get("relations", []))
    return {
        "entity_reference": entity_expected,
        "entity_matches": entity_agree,
        "entity_positive_coverage": entity_agree / entity_expected if entity_expected else None,
        "relation_reference": relation_expected,
        "relation_matches": relation_agree,
        "relation_positive_coverage": relation_agree / relation_expected if relation_expected else None,
        "link_matches": link_agree,
        "link_comparable": link_expected,
        "link_agreement": link_agree / link_expected if link_expected else None,
        "span_valid_fraction": mention_valid / mention_total if mention_total else None,
        "valid_spans": mention_valid,
        "evidence_guard_fraction": evidence_valid / relation_total if relation_total else None,
        "accepted_relation_predictions": evidence_valid,
    }


def build_silver(root, output, graph, dictionary):
    supported = defaultdict(set)
    for row in graph["edges"]:
        if row["validation_status"] in {"source_supported_candidate", "human_verified"}:
            supported[(row["source"], row["target"])].add(row["relation"])
    samples = read_jsonl(root / "data/annotations/ner_annotation_candidates.jsonl")
    references = {}
    for row in samples:
        mentions = dictionary.spans(row["text"], reference=True)
        references[row["sample_id"]] = {
            **row,
            "entities": mentions,
            "relations": silver_relations(row["text"], mentions, supported),
        }
    jsonl(
        output / "silver_entity_annotations.jsonl",
        (
            {
                "sample_id": key,
                "document_id": row["document_id"],
                "split": row["split"],
                "entities": row["entities"],
            }
            for key, row in references.items()
        ),
    )
    jsonl(
        output / "silver_relation_annotations.jsonl",
        (
            {
                "sample_id": key,
                "document_id": row["document_id"],
                "split": row["split"],
                "relations": row["relations"],
            }
            for key, row in references.items()
        ),
    )
    coverage = []
    for split in ("development", "test"):
        rows = [r for r in references.values() if r["split"] == split]
        coverage.append(
            {
                "split": split,
                "examples": len(rows),
                "examples_with_entities": sum(bool(r["entities"]) for r in rows),
                "examples_with_relations": sum(bool(r["relations"]) for r in rows),
                "entity_labels": sum(len(r["entities"]) for r in rows),
                "relation_labels": sum(len(r["relations"]) for r in rows),
            }
        )
    write_table(output / "annotation_coverage.csv", coverage)
    write_table(
        output / "human_review_queue.csv",
        (
            {
                "sample_id": r["sample_id"],
                "document_id": r["document_id"],
                "source": r["source_url"],
                "split": r["split"],
                "reviewer": "",
                "decision": "",
                "notes": "",
            }
            for r in sorted(
                references.values(), key=lambda row: (not bool(row["relations"]), row["sample_id"])
            )[:40]
        ),
    )
    atomic_json(
        output / "annotation_provenance.json",
        {
            "gold_count": 0,
            "reference_type": "partial_positive_silver",
            "entity_rule": "unique exact graph canonical name on an aligned span",
            "relation_rule": "source-supported graph tuple plus relation-specific cue in the same sentence",
            "limitations": [
                "Shares the G0 dictionary with the deterministic baseline",
                "Predictions missing from the reference are unknown, so precision and F1 are undefined",
            ],
        },
    )
    return references, coverage


def choose_samples(references, split, limit, seed):
    rows = sorted(
        (row for row in references.values() if row["split"] == split), key=lambda row: row["sample_id"]
    )
    groups = defaultdict(list)
    for row in rows:
        label = "relation" if row["relations"] else "entity" if row["entities"] else "unlabeled"
        groups[label].append(row)
    rng = Random(seed)
    for group in groups.values():
        rng.shuffle(group)
    ordered = []
    while any(groups.values()) and len(ordered) < limit:
        for name in ("relation", "entity", "unlabeled"):
            if groups[name] and len(ordered) < limit:
                ordered.append(groups[name].pop())
    return ordered


def _evaluate_model(
    model,
    refs,
    rows,
    dictionary,
    instructions,
    directory,
    *,
    examples=(),
    conditioned=False,
    protocol="joint",
    new_sample_budget=None,
):
    directory.mkdir(parents=True, exist_ok=True)
    predictions = {}
    consecutive_failures = 0
    newly_attempted = 0
    for row in rows:
        index = row["sample_id"]
        target = directory / f"{index}.json"
        if target.exists():
            result = read_json(target)
        else:
            if consecutive_failures >= 3:
                break
            if new_sample_budget is not None and newly_attempted >= new_sample_budget:
                continue
            newly_attempted += 1
            hints = (
                [
                    {key: m[key] for key in ("surface", "type")}
                    for m in dictionary.spans(row["text"])
                    if m["entity_id"]
                ][:14]
                if conditioned
                else ()
            )
            try:
                result = run_inference(
                    model,
                    dictionary,
                    instructions,
                    row["text"],
                    examples=examples,
                    hints=hints,
                    protocol=protocol,
                )
            except (requests.RequestException, ValueError) as exc:
                result = {"error": type(exc).__name__, "spans": [], "relations": []}
                consecutive_failures += 1
            if "error" not in result:
                atomic_json(target, result)
        if "error" not in result:
            consecutive_failures = 0
        predictions[index] = result
    returned = [row for row in predictions.values() if "error" not in row]
    latencies = [row["latency_seconds"] for row in returned]
    decode = sum(row["decode_seconds"] for row in returned)
    return {
        **measure(predictions, refs),
        "scheduled": len(rows),
        "attempted": len(predictions),
        "returned": len(returned),
        "valid_json": sum(row["json_valid"] for row in returned),
        "valid_schema": sum(row["schema_valid"] for row in returned),
        "truncated": sum(row["finish_reason"] == "length" for row in returned),
        "failures": len(predictions) - len(returned),
        "unattempted": len(rows) - len(predictions),
        "median_latency_seconds": median(latencies) if latencies else None,
        "mean_latency_seconds": mean(latencies) if latencies else None,
        "decode_tokens_per_second": sum(row["output_tokens"] or 0 for row in returned) / decode
        if decode
        else None,
        "max_reported_model_vram_bytes": max(
            (row["loaded_model_vram_bytes"] or 0 for row in returned), default=None
        ),
        "max_reported_model_resident_bytes": max(
            (row["loaded_model_bytes"] or 0 for row in returned), default=None
        ),
    }


def run_model_benchmark(root, output, config_path, *, model_names=None, max_samples=None):
    output.mkdir(parents=True, exist_ok=True)
    graph = read_json(root / "data/snapshots/G0/preview.json")
    dictionary = Dictionary(graph)
    refs, coverage = build_silver(root, output, graph, dictionary)
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    instructions = development_examples(root)
    rows = choose_samples(refs, "development", max_samples or config["development_samples"], config["seed"])
    table = []
    best = (None, None)
    for name in model_names or config["models"]:
        try:
            model = inference_settings(root, name, root / "data/cache/model_responses", config)
        except (requests.RequestException, ValueError, KeyError) as exc:
            table.append({"model": name, "status": "BLOCKED", "reason": str(exc)})
            continue
        slug = name.replace(":", "-")
        result = _evaluate_model(model, refs, rows, dictionary, instructions, output / "predictions" / slug)
        table.append(
            {**model.metadata, "status": "PASS" if result["returned"] == len(rows) else "PARTIAL", **result}
        )
        rank = (
            (result["entity_positive_coverage"] or 0) + (result["relation_positive_coverage"] or 0),
            result["valid_schema"],
            -(result["median_latency_seconds"] or 0),
        )
        if result["valid_schema"] and (best[0] is None or rank > best[0]):
            best = (rank, model.metadata)
        try:
            model.unload()
        except requests.RequestException:
            pass
        write_table(output / "model_comparison.csv", table)
    selected = {
        "status": "PASS" if best[1] else "BLOCKED",
        "selected": best[1],
        "selection_rule": "equal-weight positive silver span and relation coverage, then schema validity, then median latency",
        "development_sample_count": len(rows),
        "prompt_sha256": sha256(instructions.encode()).hexdigest(),
        "frozen_sample_ids": [row["sample_id"] for row in rows],
    }
    write_table(output / "model_comparison.csv", table)
    write_table(output / "task_metrics.csv", table)
    write_table(
        output / "runtime_metrics.csv",
        [
            {k: v for k, v in row.items() if k == "model" or "latency" in k or "bytes" in k or "second" in k}
            for row in table
        ],
    )
    write_table(
        output / "structured_output_metrics.csv",
        [
            {
                k: v
                for k, v in row.items()
                if k
                in {
                    "model",
                    "attempted",
                    "returned",
                    "valid_json",
                    "valid_schema",
                    "span_valid_fraction",
                    "evidence_guard_fraction",
                    "truncated",
                    "failures",
                }
            }
            for row in table
        ],
    )
    write_table(output / "reference_annotation_coverage.csv", coverage)
    atomic_json(output / "selected_model.json", selected)
    return selected


def heldout_variants(root, directory, config, model, dictionary, refs, *, new_sample_budget=None):
    seed = config["seed"]
    instructions = development_examples(root)
    rows = choose_samples(refs, "test", config["evaluation_samples"], seed)
    demos = [
        {
            "passage": row["text"],
            "entities": [{k: m[k] for k in ("surface", "type")} for m in row["entities"]][:4],
        }
        for row in choose_samples(refs, "development", 6, seed + 1)
        if row["entities"]
    ][:2]
    rule_predictions = {}
    for row in rows:
        spans = dictionary.spans(row["text"])
        rule_predictions[row["sample_id"]] = {"spans": spans, "relations": rule_relations(row["text"], spans)}
    data = [{"method": "dictionary_and_rules", "attempted": len(rows), **measure(rule_predictions, refs)}]
    if model:
        for name, examples, conditioned, protocol in (
            ("slm_zero_shot", (), False, "joint"),
            ("slm_few_shot", demos, False, "joint"),
            (
                "slm_context_conditioned",
                (),
                True,
                "candidate_assisted" if "window_chars" in config else "joint",
            ),
        ):
            data.append(
                {
                    "method": name,
                    **_evaluate_model(
                        model,
                        refs,
                        rows,
                        dictionary,
                        instructions,
                        directory / name,
                        examples=examples,
                        conditioned=conditioned,
                        protocol=protocol,
                        new_sample_budget=new_sample_budget,
                    ),
                }
            )
    return data


def benchmark_extraction_protocols(root, output, config_path, model, *, limit=16):
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    graph = read_json(root / "data/snapshots/G0/preview.json")
    dictionary = Dictionary(graph)
    refs, _ = build_silver(root, output / "silver", graph, dictionary)
    rows = choose_samples(refs, "development", limit, config["seed"])
    selected_ids = {row["sample_id"] for row in rows}
    comparison = []
    for protocol in ("joint", "separate_ner_re", "candidate_assisted"):
        comparison.append(
            {
                "protocol": protocol,
                **_evaluate_model(
                    model,
                    {key: refs[key] for key in selected_ids},
                    rows,
                    dictionary,
                    development_examples(root),
                    output / "predictions" / protocol,
                    conditioned=protocol == "candidate_assisted",
                    protocol=protocol,
                ),
            }
        )
    best = max(
        comparison,
        key=lambda p: (
            (p["entity_positive_coverage"] or 0) + (p["relation_positive_coverage"] or 0),
            p["valid_schema"],
            -(p["median_latency_seconds"] or 0),
        ),
    )
    summary = {
        "status": "PASS" if all(p["returned"] == len(rows) for p in comparison) else "PARTIAL",
        "selection_scope": "development_positive_silver",
        "selected_protocol": best["protocol"],
        "samples": len(rows),
        "model": model.metadata,
        "options": model.options,
        "sample_ids": [row["sample_id"] for row in rows],
    }
    write_table(output / "protocol_comparison.csv", comparison)
    atomic_json(output / "protocol_manifest.json", summary)
    return summary


def compare_heldout_checkpoints(root, output):
    """Stratify silver agreement on the identical completed items across extraction methods."""
    methods = ("slm_zero_shot", "slm_few_shot", "slm_context_conditioned")
    checkpoints = {
        method: {path.stem: path for path in (output / "predictions" / method).glob("*.json")}
        for method in methods
    }
    common = set.intersection(*(set(paths) for paths in checkpoints.values()))
    if not common:
        return {"completed_common_samples": 0}
    candidates = {
        row["sample_id"]: row for row in read_jsonl(root / "data/annotations/ner_annotation_candidates.jsonl")
    }
    ent = {
        row["sample_id"]: row["entities"]
        for row in read_jsonl(output / "silver/silver_entity_annotations.jsonl")
    }
    rel = {
        row["sample_id"]: row["relations"]
        for row in read_jsonl(output / "silver/silver_relation_annotations.jsonl")
    }
    if any(candidates[key]["split"] != "test" for key in common):
        raise ValueError("Held-out checkpoint contains a development sample")
    dictionary = Dictionary(read_json(root / "data/snapshots/G0/preview.json"))
    rows, entities, relations = [], [], []
    expected = {key: {"entities": ent[key], "relations": rel[key]} for key in common}
    for method in ("dictionary_and_rules", *methods):
        predictions = {}
        for key in sorted(common):
            if method == "dictionary_and_rules":
                text = candidates[key]["text"]
                spans = dictionary.spans(text)
                predictions[key] = {"spans": spans, "relations": rule_relations(text, spans)}
            else:
                predictions[key] = read_json(checkpoints[method][key])
        rows.append({"method": method, "n": len(common), **measure(predictions, expected)})
        for kind in NODE_TYPES:
            totals = [
                {"entities": [m for m in ent[key] if m["type"] == kind], "relations": []}
                for key in predictions
            ]
            by_type = measure(predictions, dict(zip(predictions, totals, strict=True)))
            entities.append(
                {
                    "method": method,
                    "entity_type": kind,
                    **{k: v for k, v in by_type.items() if k.startswith(("entity_", "link_"))},
                }
            )
        for predicate in SEMANTIC:
            totals = [
                {"entities": [], "relations": [r for r in rel[key] if r["predicate"] == predicate]}
                for key in predictions
            ]
            by_relation = measure(predictions, dict(zip(predictions, totals, strict=True)))
            relations.append(
                {
                    "method": method,
                    "predicate": predicate,
                    **{k: v for k, v in by_relation.items() if k.startswith("relation_")},
                }
            )
    write_table(output / "heldout_common_comparison.csv", rows)
    write_table(output / "ner_metrics_by_entity_type.csv", entities)
    write_table(output / "relation_metrics_by_type.csv", relations)
    write_table(
        output / "entity_linking_comparison.csv",
        [{k: v for k, v in row.items() if k in {"method", "n"} or k.startswith("link_")} for row in rows],
    )
    return {"completed_common_samples": len(common)}
