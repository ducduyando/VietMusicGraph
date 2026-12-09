"""Evaluate independently worded questions against frozen graph references."""

from collections import defaultdict

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.qa_metrics import aggregate, evaluate_prediction
from vietmusicgraph.graphrag.model_reasoning import model_plan
from vietmusicgraph.workflows.research_inputs import read_jsonl

REWORDED = {"paraphrase", "implicit_reference", "alias", "multi_relation", "graph_and_network"}
ABSTENTION = {"ambiguous_name", "unsupported"}
FIELDS = ("exact_match", "f1", "abstention_correct", "entity_target_recall", "required_hop_satisfaction")


def challenge_records(challenge, benchmark):
    references = {row["question_id"]: row for row in benchmark if row["split"] == "test"}
    seen = set()
    for row in challenge:
        key, category, question = (row[name] for name in ("id", "category", "question"))
        reference_id = row.get("reference_id")
        if key in seen or not key.strip() or not question.strip():
            raise ValueError(f"Missing or duplicate challenge value for {key!r}")
        seen.add(key)
        if category in REWORDED:
            if reference_id not in references:
                raise ValueError(f"Missing frozen test reference for {key}")
            reference = references[reference_id]
            if (
                not reference["answerable"]
                or reference["question"].strip().casefold() == question.strip().casefold()
            ):
                raise ValueError(f"Expected a reworded answerable question for {key}")
            if category == "multi_relation" and reference["required_hops"] < 2:
                raise ValueError(f"Expected a multi-hop reference for {key}")
            if category == "graph_and_network" and not reference["uses_analytics"]:
                raise ValueError(f"Expected a network analytics reference for {key}")
        elif category in ABSTENTION and reference_id is None:
            reference = {
                "intent": "unknown",
                "target_entities": [],
                "reference_entities": [],
                "reference_number": None,
                "reference_edge_ids": [],
                "reference_source_urls": [],
                "required_hops": 0,
                "answerable": False,
                "split": "test",
            }
        else:
            raise ValueError(f"Invalid challenge category or reference for {key}")
        yield {**reference, "question_id": key, "question_type": category, "question": question}, reference


def run_language_challenge(
    service, challenge, benchmark, graph_manifest, network_manifest, output, *, model=None
):
    identity = {
        "challenge_sha256": sha256(challenge),
        "reference_sha256": sha256(benchmark),
        "snapshot_sha256": sha256(graph_manifest),
        "analytics_sha256": sha256(network_manifest),
        "reference_scope": "frozen graph-derived answers and authored abstention expectations",
    }
    if model:
        identity["model"] = model.metadata
        identity["inference_options"] = model.options
    manifest = output / "benchmark_manifest.json"
    if manifest.exists() and read_json(manifest)["identity"] != identity:
        raise ValueError("Use a new run ID for changed language challenge inputs")
    items = list(challenge_records(read_jsonl(challenge), read_jsonl(benchmark)))
    if not items:
        raise ValueError("The language challenge is empty")
    by_category = defaultdict(list)
    comparisons = []
    plan_scores = defaultdict(list)
    model_request_failures = 0
    for row, reference in items:
        results = {"challenge": row}
        if "question" in reference:
            results["original"] = reference
        planned = None
        if model:
            planned, state = model_plan(service, model, row["question"])
            results["model_planner"] = row
            model_request_failures += state.get("reason") in {
                "ConnectionError",
                "ReadTimeout",
                "ConnectTimeout",
                "HTTPError",
                "Timeout",
            }
        for variant, entry in results.items():
            response = service.answer(
                entry["question"],
                method="deterministic",
                limit=6,
                planned=planned if variant == "model_planner" else None,
            )
            scores = evaluate_prediction(
                entry, response, service.repository, graph_method=True, corpus_source_chunks={}
            )
            by_category[(row["question_type"], variant)].append(scores)
            comparisons.append({**scores, "question_id": row["question_id"], "variant": variant})
            if variant == "model_planner":
                plan_scores[(row["question_type"], state["mode"])].append(
                    {
                        "intent_correct": planned.intent == row["intent"] if row["answerable"] else None,
                        "entities_correct": set(planned.selected_entities) == set(row["target_entities"])
                        if row["answerable"]
                        else None,
                        "exact_match": scores["exact_match"],
                        "abstention_correct": scores["abstention_correct"],
                    }
                )
    totals = [
        {"category": category, "variant": variant, **aggregate(rows, FIELDS)}
        for (category, variant), rows in sorted(by_category.items())
    ]
    summary = {"identity": identity, "questions": len(items), "status": "PASS"}
    write_table(output / "item_metrics.csv", comparisons)
    write_table(output / "language_challenge_comparison.csv", totals)
    if plan_scores:
        summary["model_request_failures"] = model_request_failures
        if model_request_failures:
            summary["status"] = "PARTIAL"
        write_table(
            output / "language_planning_metrics.csv",
            [
                {
                    "category": category,
                    "mode": mode,
                    **aggregate(
                        rows, ("intent_correct", "entities_correct", "exact_match", "abstention_correct")
                    ),
                }
                for (category, mode), rows in sorted(plan_scores.items())
            ],
        )
    atomic_json(manifest, summary)
    return summary
