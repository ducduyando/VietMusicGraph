"""Evaluate fact-preserving production answers against matched deterministic answers."""

from collections import Counter
from statistics import median

import yaml

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.fair_graphrag import common_test_questions
from vietmusicgraph.evaluation.qa_benchmark import ANSWER, _setup
from vietmusicgraph.evaluation.qa_metrics import aggregate, evaluate_prediction, paired_bootstrap
from vietmusicgraph.graphrag.model_reasoning import production_answer, verbalize_verified_answer
from vietmusicgraph.workflows.research_inputs import read_jsonl


def run_production_qa(root, output, config, model, analytics, reference, *, limit=85, budget=None):
    options = yaml.safe_load(config.read_text(encoding="utf-8"))
    snapshot = root / options["snapshot"]
    rows = common_test_questions(read_jsonl(reference), options["seed"], limit)
    if not rows:
        raise ValueError("The reference has no test questions")
    service, dense = _setup(root, snapshot, analytics, options, None)
    manifest = output / "identity.json"
    identity = {
        "reference_sha256": sha256(reference),
        "snapshot_sha256": sha256(snapshot / "manifest.json"),
        "config_sha256": sha256(config),
        "model": model.metadata,
        "options": model.options,
        "questions": len(rows),
    }
    if manifest.is_file() and read_json(manifest) != identity:
        raise ValueError("Use a new run ID for different benchmark inputs")
    atomic_json(manifest, identity)
    scores, modes, new = [], Counter(), 0
    for row in rows:
        question, key = row["question"], row["question_id"]
        checkpoint = output / "checkpoints" / f"{key}.json"
        base = service.answer(question, method="deterministic", limit=6)
        if checkpoint.is_file():
            predictions = read_json(checkpoint)
        elif budget is not None and new >= budget:
            continue
        else:
            verbalized = verbalize_verified_answer(model, question, base)
            verbalized["latency_ms"] += verbalized.get("generation_ms", 0)
            predictions = {
                "verified_graph_qa_with_slm_verbalization": verbalized,
                "production_hybrid": production_answer(service, model, question, limit=6),
            }
            atomic_json(checkpoint, predictions)
            new += 1
        preserving = predictions["verified_graph_qa_with_slm_verbalization"]
        if any(
            preserving[k] != base[k]
            for k in ("facts", "paths", "sources", "answer_entities", "numeric_answer")
        ):
            raise ValueError("Presentation changed authoritative fields")
        for mode, result in {"deterministic_graph_qa": base, **predictions}.items():
            scores.append(
                {
                    **evaluate_prediction(
                        row, result, service.repository, graph_method=True, corpus_source_chunks={}
                    ),
                    "method": mode,
                }
            )
            modes[mode, result.get("execution_mode", "deterministic")] += 1
    write_table(
        output / "method_comparison.csv",
        [
            {
                "method": method,
                **aggregate(items, ANSWER),
                "median_latency_ms": median(row["latency_ms"] for row in items),
            }
            for method in sorted({row["method"] for row in scores})
            if (items := [row for row in scores if row["method"] == method])
        ],
    )
    write_table(
        output / "execution_modes.csv",
        [
            {"method": method, "execution_mode": mode, "count": count}
            for (method, mode), count in sorted(modes.items())
        ],
    )
    write_table(
        output / "paired_bootstrap.csv",
        [
            paired_bootstrap(scores, method, "deterministic_graph_qa", "f1", seed=options["seed"])
            for method in ("production_hybrid", "verified_graph_qa_with_slm_verbalization")
        ],
    )
    paired = len(scores) // 3
    summary = {
        "status": "PASS" if paired == len(rows) else "PARTIAL",
        "planned": len(rows),
        "paired_complete": paired,
        "dense": dense,
        "reference_scope": "graph_derived",
    }
    atomic_json(output / "summary.json", summary)
    return summary
