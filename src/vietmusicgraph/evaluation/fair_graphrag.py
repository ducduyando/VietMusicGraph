"""Evaluate all answer-generation and deterministic methods on identical questions."""

from collections import Counter, defaultdict
from hashlib import sha256 as digest
import json
from statistics import median

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.evaluation.qa_benchmark import ANSWER, _generated_answer, _setup
from vietmusicgraph.evaluation.qa_metrics import aggregate, evaluate_prediction, paired_bootstrap
from vietmusicgraph.graphrag.model_reasoning import grounded_generation, model_plan
from vietmusicgraph.graphrag.service import PlannedQuestion
from vietmusicgraph.workflows.research_inputs import read_jsonl

METHODS = {
    "vanilla_slm": None,
    "lexical_rag": "lexical",
    "vector_rag": "dense",
    "graph_rag": "multi_hop",
    "hybrid_graphrag": "hybrid",
    "hybrid_graphrag_sna": "hybrid_sna",
    "deterministic_graph_qa": "deterministic",
}
DETAIL = (
    "path_validity",
    "path_relevance",
    "citation_validity",
    "unsupported_answer",
    "entity_target_recall",
    "text_source_recall_at_k",
    "required_hop_satisfaction",
)
TEXT_MODEL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["answers", "citations", "count", "abstain"],
    "properties": {
        "answers": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
        "citations": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "required": ["chunk_id", "quote"],
                "additionalProperties": False,
                "properties": {"chunk_id": {"type": "string"}, "quote": {"type": "string"}},
            },
        },
        "count": {
            "anyOf": [{"type": "null"}, {"type": "integer"}, {"type": "array", "items": {"type": "integer"}}]
        },
        "abstain": {"type": "boolean"},
    },
}


def _ablations(service, rows, model_plans, corpus_sources):
    score_rows = []
    constructors = {
        "deterministic_with_slm_plan": ("deterministic", {}),
        "without_entity_linking": ("deterministic", {"entity_linking": False}),
        "without_multi_hop": ("one_hop", {}),
        "without_schema_constraints": ("deterministic", {"schema_constraints": False}),
        "without_evidence_validation": ("deterministic", {"validate_evidence": False}),
        "without_network_statistics": ("multi_hop", {}),
    }
    for row in rows:
        for method, (mode, options) in constructors.items():
            plan = model_plans.get(row["question_id"]) if method == "deterministic_with_slm_plan" else None
            result = service.answer(row["question"], method=mode, limit=6, planned=plan, **options)
            score = evaluate_prediction(
                row, result, service.repository, graph_method=True, corpus_source_chunks=corpus_sources
            )
            score_rows.append({**score, "method": method, "generated": False, "context_chars": 0})
    return score_rows


def common_test_questions(rows, seed, limit):
    groups = defaultdict(list)
    for row in rows:
        if row["split"] == "test":
            groups[(row["question_type"], row["required_hops"], row["answerable"])].append(row)
    for group in groups.values():
        group.sort(key=lambda row: digest(f"{seed}:{row['question_id']}".encode()).hexdigest(), reverse=True)
    selected = []
    while any(groups.values()) and len(selected) < limit:
        for key in sorted(groups):
            if groups[key] and len(selected) < limit:
                selected.append(groups[key].pop())
    return selected


def _summarize(scores, by=()):
    groups = defaultdict(list)
    fields = ("method", *by)
    for row in scores:
        groups[tuple(row[key] for key in fields)].append(row)
    return [
        {
            **dict(zip(fields, key, strict=True)),
            **aggregate(rows, ANSWER + DETAIL),
            "latency_p50_ms": median(row["latency_ms"] for row in rows if row.get("latency_ms") is not None),
            "generated": sum(bool(row.get("generated")) for row in rows),
            "context_chars_mean": sum(row["context_chars"] for row in rows) / len(rows),
        }
        for key, rows in sorted(groups.items())
    ]


def run_fair_qa(root, output, config, model, analytics, reference, *, limit=44, calls=0):
    """Checkpoints are keyed by the sealed method protocol and frozen question IDs."""
    options = yaml.safe_load(config.read_text(encoding="utf-8"))
    rows = common_test_questions(read_jsonl(reference), options["seed"], limit)
    if not rows:
        raise ValueError("The reference contains no test questions")
    service, dense_status = _setup(root, root / options["snapshot"], analytics, options, None)
    if not service.dense:
        return {"status": "BLOCKED", "reason": "Dense text index unavailable", "dense": dense_status}
    prompt_file = root / "prompts/answer_generation/graph_qa.md"
    protocol = {
        "version": "grounded-v1",
        "reference_sha256": sha256(reference),
        "config_sha256": sha256(config),
        "snapshot_sha256": sha256(root / options["snapshot"] / "preview.json"),
        "prompt_sha256": sha256(prompt_file),
        "methods": list(METHODS),
        "question_ids": [r["question_id"] for r in rows],
        "model": model.metadata,
        "options": model.options,
        "thinking": model.thinking,
        "retrieval_limit": 6,
    }
    manifest = output / "benchmark_identity.json"
    if manifest.exists() and read_json(manifest) != protocol:
        raise FileExistsError("Use a different run ID for a materially different QA experiment")
    atomic_json(manifest, protocol)
    prompt = prompt_file.read_text(encoding="utf-8")
    corpus_source_chunks = defaultdict(set)
    for chunk in service.text_index.chunks:
        corpus_source_chunks[chunk["revision_url"]].add(chunk["chunk_id"])
    scores, predictions, plans = [], [], []
    issued = 0
    for row in rows:
        question, key = row["question"], row["question_id"]
        plan = None
        for method, mode in METHODS.items():
            path = output / "checkpoints" / method / f"{key}.json"
            if path.exists():
                predicted = read_json(path)
            else:
                if calls and issued >= calls and method != "deterministic_graph_qa":
                    continue
                if method == "deterministic_graph_qa":
                    predicted = service.answer(question, method=mode, limit=6)
                    predicted["execution_mode"] = "deterministic"
                elif method in {"vanilla_slm", "lexical_rag", "vector_rag"}:
                    if not mode:
                        base = {
                            "facts": [],
                            "paths": [],
                            "sources": [],
                            "retrieval": {},
                            "context": {"text_chunks": []},
                            "abstained": True,
                            "answer": None,
                            "answer_entities": [],
                            "numeric_answer": None,
                            "latency_ms": 0.0,
                        }
                    else:
                        base = service.answer(question, method=mode, limit=6)
                    issued += 1
                    try:
                        predicted = _generated_answer(
                            base,
                            row,
                            service,
                            lambda instruction: model.generate(instruction, TEXT_MODEL_SCHEMA)["text"],
                            prompt,
                            method={"vanilla_slm": "M0", "lexical_rag": "M1", "vector_rag": "M2"}[method],
                            cache=output / "generation_cache",
                            identity={**model.metadata, "options": model.options},
                        )
                    except (ValueError, requests.RequestException):
                        continue
                    retrieval = [
                        {"chunk_id": item["chunk_id"], "excerpt": item["text"][:380]}
                        for item in predicted["context"]["text_chunks"][:4]
                    ]
                    predicted["context_characters"] = (
                        len(json.dumps(retrieval, ensure_ascii=False)) if mode else 0
                    )
                else:
                    if plan is None:
                        plan, planning = model_plan(service, model, question, max_hops=options["max_hops"])
                    base = service.answer(question, method=mode, planned=plan, limit=6)
                    predicted = grounded_generation(service, model, question, base, fallback=False)
                    predicted["planning"] = planning
                    predicted["latency_ms"] += planning.get("latency_ms", 0) + predicted.get(
                        "generation_ms", 0
                    )
                    issued += 1
                    if predicted.get("generation_status") in {"ReadTimeout", "ConnectionError", "HTTPError"}:
                        continue
                atomic_json(path, predicted)
            predictions.append({"question_id": key, "variant": method, **predicted})
            score = evaluate_prediction(
                row,
                predicted,
                service.repository,
                graph_method=method not in {"vanilla_slm", "lexical_rag", "vector_rag"},
                corpus_source_chunks=corpus_source_chunks,
            )
            scores.append(
                {
                    **score,
                    "method": method,
                    "generated": predicted.get("generation_status") in {"schema_valid", "verified"}
                    and not predicted["abstained"],
                    "context_chars": predicted.get(
                        "context_characters", sum(len(c["text"]) for c in predicted["context"]["text_chunks"])
                    ),
                }
            )
            if method == "hybrid_graphrag_sna" and predicted.get("planning"):
                plans.append(
                    {
                        "question_id": key,
                        "mode": predicted["planning"]["mode"],
                        "expected_intent": row["intent"],
                        "predicted_intent": predicted["intent"],
                        "correct_entities": set(predicted["plan"]["selected_entities"])
                        == set(row["target_entities"]),
                    }
                )
    coverage = Counter(row["method"] for row in scores)
    grouped = defaultdict(set)
    for item in scores:
        grouped[item["question_id"]].add(item["method"])
    matched = {key for key, methods in grouped.items() if methods == METHODS.keys()}
    comparable = [row for row in scores if row["question_id"] in matched]
    frozen_plans = {
        record["question_id"]: PlannedQuestion(**record["plan"])
        for record in predictions
        if record["variant"] == "hybrid_graphrag_sna" and record["question_id"] in matched
    }
    ablations = _ablations(
        service, [row for row in rows if row["question_id"] in matched], frozen_plans, corpus_source_chunks
    )
    write_table(output / "ablation_results.csv", _summarize(ablations))
    jsonl(output / "predictions.jsonl", predictions)
    write_table(output / "item_metrics.csv", scores)
    write_table(output / "graphrag_method_comparison.csv", _summarize(comparable))
    write_table(output / "graphrag_metrics_by_hop.csv", _summarize(comparable, ("required_hops",)))
    write_table(output / "graphrag_metrics_by_question_type.csv", _summarize(comparable, ("question_type",)))
    write_table(
        output / "paired_bootstrap.csv",
        [
            paired_bootstrap(comparable + ablations, left, right, "f1", seed=options["seed"])
            for left, right in (
                ("hybrid_graphrag", "graph_rag"),
                ("hybrid_graphrag_sna", "hybrid_graphrag"),
                ("vector_rag", "lexical_rag"),
                ("hybrid_graphrag_sna", "deterministic_graph_qa"),
                *(
                    ("deterministic_graph_qa", label)
                    for label in sorted({row["method"] for row in ablations})
                ),
            )
        ],
    )
    write_table(output / "error_analysis.csv", [item for item in scores if item.get("exact_match") == 0])
    write_table(output / "query_plan_predictions.csv", plans)
    grouped_plans = defaultdict(list)
    for row in plans:
        grouped_plans[row["mode"]].append(row)
    write_table(
        output / "query_planning_metrics.csv",
        [
            {
                "mode": mode,
                "n": len(items),
                "correct_intent": sum(r["expected_intent"] == r["predicted_intent"] for r in items),
                "correct_entities": sum(r["correct_entities"] for r in items),
            }
            for mode, items in sorted(grouped_plans.items())
        ],
    )
    summary = {
        "status": "PASS" if len(matched) == len(rows) else "PARTIAL",
        "planned": len(rows),
        "paired_complete": len(matched),
        "method_counts": dict(coverage),
        "reference_scope": "graph_derived",
    }
    atomic_json(output / "benchmark_summary.json", summary)
    return summary
