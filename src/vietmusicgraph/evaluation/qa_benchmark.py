"""Run and persist graph-derived QA variants, ablations and aligned comparisons."""

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
from time import perf_counter

import yaml

from vietmusicgraph.core.io import atomic_json, atomic_text, file_lock, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.qa_metrics import aggregate, evaluate_prediction, paired_bootstrap, quantiles
from vietmusicgraph.evaluation.qa_questions import REFERENCE_VERSION, make_questions
from vietmusicgraph.graphrag.service import GraphQA
from vietmusicgraph.graphrag.text_index import DenseTextIndex, E5Embedder, E5_ID, E5_REVISION
from vietmusicgraph.models import StructuredOutputParser

METHODS = {
    "M0": "vanilla_slm",
    "M1": "lexical",
    "M2": "dense",
    "M3": "one_hop",
    "M4": "multi_hop",
    "M5": "hybrid",
    "M6": "hybrid_sna",
    "M7": "deterministic",
}
ABLATIONS = {"A0": "M0", "A1": "M1", "A2": "M3", "A3": "M4", "A4": "M5", "A5": "M6"}
ANSWER = ("exact_match", "precision", "recall", "f1", "numeric_correct", "abstention_correct")
RETRIEVAL = (
    "entity_target_recall",
    "evidence_recall",
    "text_source_recall_at_k",
    "text_source_hit_at_k",
    "text_source_precision_at_k",
    "text_source_reciprocal_rank",
)
REASONING = ("path_validity", "path_relevance", "required_hop_satisfaction")
EVIDENCE = ("citation_validity", "unsupported_answer")


def _records(path, rows):
    atomic_text(path, "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows))


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _masked_targets(rows, seed, per_stratum):
    strata = defaultdict(list)
    for row in rows:
        if row["split"] == "test":
            strata[row["question_type"]].append(row["question_id"])
    rng = random.Random(seed)
    return {
        identifier
        for group in sorted(strata)
        for identifier in rng.sample(strata[group], min(per_stratum, len(strata[group])))
    }


def _generated_answer(base, row, service, model, prompt_template, *, method, cache, identity):
    chunks = base["context"]["text_chunks"] if method != "M0" else []
    context = [{"chunk_id": chunk["chunk_id"], "excerpt": chunk["text"][:380]} for chunk in chunks[:4]]
    prompt = (
        prompt_template
        + "\nCâu hỏi: "
        + row["question"]
        + "\n"
        + (
            "Ngữ cảnh: " + json.dumps(context, ensure_ascii=False)
            if method != "M0"
            else "Không có ngữ cảnh truy xuất. Dùng hiểu biết của mô hình và không điền citations."
        )
    )
    key = _hash({"prompt": prompt, "model_identity": identity})
    stored = cache / f"{key}.json" if cache is not None else None
    if stored is not None and stored.exists():
        record = read_json(stored)
        raw, generation_ms = record["raw"], record["generation_ms"]
    else:
        started = perf_counter()
        raw = model(prompt)
        if not isinstance(raw, str) or len(raw) > 50_000:
            raise ValueError("Expected bounded text from the configured language model")
        generation_ms = (perf_counter() - started) * 1000
        if stored is not None:
            atomic_json(stored, {"raw": raw, "generation_ms": generation_ms})
    base.update(
        model={"identity": identity},
        generation_ms=generation_ms,
        latency_ms=base["latency_ms"] + generation_ms,
    )
    try:
        parsed = StructuredOutputParser().parse(raw, lambda candidate: candidate)
        names, citations = parsed.get("answers", []), parsed.get("citations", [])
        if not isinstance(names, list) or not isinstance(citations, list):
            raise ValueError("Missing answer lists")
        if not isinstance(parsed.get("abstain"), bool):
            raise ValueError("Missing boolean abstention")
        counter = parsed.get("count")
        if not (
            counter is None
            or (type(counter) is int and counter >= 0)
            or (
                isinstance(counter, list)
                and len(counter) <= 6
                and all(type(item) is int and item >= 0 for item in counter)
            )
        ):
            raise ValueError("Invalid numeric answer")
    except (ValueError, TypeError):
        base.update(
            abstained=True,
            abstention_reason="Đầu ra mô hình không đúng schema.",
            generation_status="schema_invalid",
        )
        return base
    base["generation_status"] = "schema_valid"
    names = [name[:200] for name in names[:20] if isinstance(name, str) and name.strip()]
    ids = []
    for name in names:
        options = service.repository.lookup(name, limit=10)
        exact = [item["id"] for item in options if item["match"] == "exact_or_alias"]
        if len(exact) == 1:
            ids.append(exact[0])
    passages = {chunk["chunk_id"]: chunk for chunk in chunks[:4]}
    valid, invalid = [], []
    for citation in citations[:10]:
        if not isinstance(citation, dict):
            invalid.append(None)
            continue
        chunk = passages.get(str(citation.get("chunk_id", "")))
        quote = citation.get("quote")
        if (
            not isinstance(quote, str)
            or len(quote.strip()) < 8
            or not chunk
            or quote.strip() not in chunk["text"][:380]
        ):
            invalid.append(citation.get("chunk_id"))
            continue
        valid.append(
            {
                "type": "text_evidence",
                "url": chunk["revision_url"],
                "source_url": chunk["revision_url"],
                "chunk_id": chunk["chunk_id"],
                "quote": quote.strip(),
                "citation_valid": True,
                "rights": chunk["source_rights"],
                "attribution_url": chunk.get("attribution_url"),
            }
        )
    withheld = parsed["abstain"] or (not names and counter is None) or (method != "M0" and not valid)
    base.update(
        answer=None if withheld else ", ".join(names) or str(counter),
        abstained=withheld,
        abstention_reason="Chưa đủ chứng cứ để kết luận." if withheld else None,
        answer_entities=[] if withheld else list(dict.fromkeys(ids)),
        numeric_answer=None if withheld else counter,
        sources=valid,
        invalid_citations=invalid,
        evidence_status="verified_quote_presence" if valid else "insufficient",
    )
    return base


def _aggregate_by(scores, groups, fields):
    output = []
    strata = defaultdict(list)
    for row in scores:
        key = tuple(row[group] for group in groups)
        strata[key].append(row)
    for key, rows in sorted(strata.items()):
        output.append({**dict(zip(groups, key, strict=True)), **aggregate(rows, fields)})
    return output


def _setup(root, snapshot, analytics_dir, options, dense):
    service = GraphQA.from_paths(
        snapshot, root / options["corpus"], analytics_dir, eligibility=options["eligibility"]
    )
    dense_status = {"status": "disabled" if dense is False else "pending"}
    if dense is False:
        return service, dense_status
    if dense is not None:
        service.dense = dense
        return service, {"status": "available_configured_index"}
    block = options["dense"]
    if block["model_id"] != E5_ID or block["revision"] != E5_REVISION:
        raise ValueError("Configured dense model revision differs from the implemented E5 encoder")
    try:
        encoder = E5Embedder(root / block["model_directory"], threads=block["threads"])
        started = perf_counter()
        service.dense = DenseTextIndex(
            service.text_index, encoder, root / block["cache_directory"], batch_size=block["batch_size"]
        )
        dense_status = {
            "status": "available",
            "model_id": E5_ID,
            "revision": E5_REVISION,
            "model_sha256": encoder.model_digest,
            "tokenizer_sha256": encoder.tokenizer_digest,
            "index_cache_key": service.dense.cache_key,
            "vectors": len(service.dense.vectors),
            "dimensions": service.dense.vectors.shape[1],
            "load_or_build_time_s": perf_counter() - started,
        }
    except (FileNotFoundError, ImportError, OSError, RuntimeError, ValueError) as exc:
        dense_status = {"status": "blocked", "reason": f"{type(exc).__name__}: {exc}"}
    return service, dense_status


def _prediction(row, method, service, options, model, model_identity, prompt, cache, model_selection):
    path = METHODS[method] if method in METHODS else "hybrid_sna"
    if method == "M0":
        result = {
            "abstained": True,
            "answer": None,
            "answer_entities": [],
            "numeric_answer": None,
            "paths": [],
            "facts": [],
            "sources": [],
            "context": {"text_chunks": []},
            "retrieval": {},
            "latency_ms": 0.0,
        }
    else:
        result = service.answer(
            row["question"],
            method=path,
            max_hops=options["max_hops"],
            limit=options["max_results"],
            entity_linking=method != "without_entity_linking",
            schema_constraints=method != "without_schema_constraints",
            validate_evidence=method != "without_post_evidence_check",
        )
    if method in {"M0", "M1", "M2"} and row["question_id"] in model_selection and model is not None:
        try:
            return _generated_answer(
                result, row, service, model, prompt, method=method, cache=cache, identity=model_identity
            )
        except (RuntimeError, ValueError, OSError) as exc:
            return {**result, "generation_status": "failed", "generation_error": str(exc)}
    return result


def _run(
    root, output_dir, snapshot, analytics_dir, seed, model, model_identity, dense, options, reference_file
):
    service, dense_status = _setup(root, snapshot, analytics_dir, options, dense)
    if model is not None and not model_identity:
        raise ValueError("An immutable model identity is required for generation caching")
    snapshot_file = snapshot / "preview.json" if snapshot.is_dir() else snapshot
    identity = {
        "snapshot": service.repository.snapshot_id,
        "snapshot_sha256": sha256(snapshot_file),
        "corpus_manifest_sha256": sha256(root / options["corpus"] / "manifest.json"),
        "seed": seed,
        "reference_version": REFERENCE_VERSION,
        "generative_model": model_identity,
        "eligibility": options["eligibility"],
        "analytics_available": service.analytics is not None,
        "dense_status": {key: dense_status.get(key) for key in ("status", "model_sha256", "index_cache_key")},
        "settings": options,
        "reference_override_sha256": sha256(reference_file) if reference_file else None,
    }
    state_path = output_dir / "experiment_manifest.json"
    if state_path.exists() and read_json(state_path)["identity"] != identity:
        raise ValueError("Experiment inputs changed. Choose a different result directory.")
    atomic_json(state_path, {"identity": identity, "status": "RUNNING", "dense": dense_status})
    if reference_file:
        with Path(reference_file).open(encoding="utf8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
        rows = [
            row
            for row in rows
            if not row["uses_analytics"]
            and (
                not row["answerable"]
                or set(row["target_entities"]) <= service.repository.nodes.keys()
                and set(row["reference_edge_ids"]) <= service.repository.edges.keys()
            )
        ]
    else:
        rows = make_questions(service, seed=seed)
    if not rows:
        raise ValueError("No benchmark questions available for the selected snapshot")
    _records(output_dir / "benchmark_questions.jsonl", rows)
    _records(
        output_dir / "reference_answers.jsonl",
        [{key: value for key, value in row.items() if key != "question"} for row in rows],
    )
    corpus_source_chunks = defaultdict(set)
    for chunk in service.text_index.chunks:
        corpus_source_chunks[chunk["revision_url"]].add(chunk["chunk_id"])
    model_selection = (
        _masked_targets(rows, seed, options["generation_examples_per_stratum"]) if model else set()
    )
    prompt_file = root / "prompts/answer_generation/graph_qa.md"
    prompt = prompt_file.read_text(encoding="utf-8")
    cache = output_dir / "generation_cache"
    cache.mkdir(parents=True, exist_ok=True)
    scores, predictions = [], []
    status = []
    selected_methods = [
        *METHODS,
        "without_entity_linking",
        "without_schema_constraints",
        "without_post_evidence_check",
    ]
    for method in selected_methods:
        if method == "M0" and not model:
            status.append(
                {"method": method, "status": "BLOCKED", "reason": "no measured local SLM configured"}
            )
            continue
        if method == "M2" and not service.dense:
            status.append({"method": method, "status": "BLOCKED", "reason": "dense encoder unavailable"})
            continue
        if method == "M6" and not service.analytics:
            status.append({"method": method, "status": "BLOCKED", "reason": "matching analytics unavailable"})
            continue
        generated = 0
        evaluated = 0
        for row in rows:
            if method == "M0" and row["question_id"] not in model_selection:
                continue
            predicted = _prediction(
                row, method, service, options, model, model_identity, prompt, cache, model_selection
            )
            generated += predicted.get("generation_status") in {"schema_valid", "schema_invalid"}
            evaluated += 1
            predictions.append({"question_id": row["question_id"], "variant": method, **predicted})
            score = evaluate_prediction(
                row,
                predicted,
                service.repository,
                graph_method=method not in {"M0", "M1", "M2"},
                corpus_source_chunks=corpus_source_chunks,
            )
            if method in {"M1", "M2"} and not predicted.get("generation_status"):
                for field in (*ANSWER, *REASONING, *EVIDENCE):
                    score[field] = None
            score["method"] = method
            scores.append(score)
        execution = "PASS" if method not in {"M0", "M1", "M2"} else "PARTIAL"
        if method == "M0" and not generated:
            execution = "FAIL"
        status.append(
            {
                "method": method,
                "status": execution,
                "questions": evaluated,
                "generations": generated,
                "reason": "generation measured on matched test subset"
                if generated
                else "retrieval only"
                if method in {"M1", "M2"}
                else "",
            }
        )
        _records(output_dir / "model_predictions.jsonl", predictions)
    write_table(output_dir / "method_status.csv", status)
    write_table(output_dir / "item_metrics.csv", scores)
    method_fields = ("method", "split")
    write_table(output_dir / "overall_metrics.csv", _aggregate_by(scores, method_fields, ANSWER))
    write_table(
        output_dir / "metrics_by_question_type.csv",
        _aggregate_by(scores, (*method_fields, "question_type"), ANSWER),
    )
    write_table(
        output_dir / "metrics_by_hop.csv", _aggregate_by(scores, (*method_fields, "required_hops"), ANSWER)
    )
    write_table(output_dir / "retrieval_metrics.csv", _aggregate_by(scores, method_fields, RETRIEVAL))
    write_table(output_dir / "reasoning_metrics.csv", _aggregate_by(scores, method_fields, REASONING))
    write_table(output_dir / "evidence_metrics.csv", _aggregate_by(scores, method_fields, EVIDENCE))
    latency = []
    for group in sorted({(item["method"], item["split"]) for item in scores}):
        paired = [item for item in scores if (item["method"], item["split"]) == group]
        latency.append(
            {
                "method": group[0],
                "split": group[1],
                "n": len(paired),
                **quantiles(row["latency_ms"] for row in paired),
                **{
                    "generation_" + key: value
                    for key, value in quantiles(row["generation_ms"] for row in paired).items()
                },
            }
        )
    write_table(output_dir / "latency_metrics.csv", latency)
    error = [row for row in scores if row["exact_match"] == 0]
    write_table(output_dir / "error_analysis.csv", error, fields=list(scores[0]))
    ablation = output_dir.with_name("ablation") if output_dir.name == "graphrag" else output_dir / "ablation"
    ablation.mkdir(parents=True, exist_ok=True)
    summary = {
        row["method"]: row
        for row in _aggregate_by([r for r in scores if r["split"] == "test"], ("method",), ANSWER)
    }
    statuses = {row["method"]: row["status"] for row in status}
    write_table(
        ablation / "ablation_results.csv",
        [
            {"variant": key, "status": statuses[method], **summary.get(method, {}), "method": method}
            for key, method in ABLATIONS.items()
        ]
        + [
            {"variant": key, "status": statuses[key], **summary.get(key, {})}
            for key in selected_methods
            if key.startswith("without_")
        ],
    )
    comparisons = [
        ("M4", "M3"),
        ("M5", "M4"),
        ("M6", "M5"),
        ("M6", "without_entity_linking"),
        ("M6", "without_schema_constraints"),
        ("M6", "without_post_evidence_check"),
    ]
    bootstrap = [
        paired_bootstrap(scores, left, right, "f1", seed=seed, draws=options["bootstrap_draws"])
        for left, right in comparisons
    ]
    write_table(ablation / "paired_bootstrap.csv", bootstrap)
    result = {
        "status": "PASS",
        "scope": "graph_derived_reference",
        "question_count": len(rows),
        "test_questions": sum(row["split"] == "test" for row in rows),
        "snapshot_id": service.repository.snapshot_id,
        "methods": status,
        "test_metrics": summary,
        "dense": dense_status,
        "model_identity": model_identity,
        "actual_network_metrics": bool(service.analytics),
    }
    atomic_json(
        ablation / "experiment_manifest.json",
        {
            "snapshot_id": service.repository.snapshot_id,
            "scope": "paired_test_questions",
            "bootstrap_draws": options["bootstrap_draws"],
            "seed": seed,
            "enrichment_comparison": "common_reference_override" if reference_file else "single_snapshot",
        },
    )
    atomic_json(
        state_path,
        {
            "identity": identity,
            "status": "PASS",
            "metrics": result,
            "checksums": {
                file.name: sha256(file)
                for file in output_dir.iterdir()
                if file.suffix in {".csv", ".jsonl"} and file.is_file()
            },
        },
    )
    return result


def run_qa_benchmark(
    root,
    output_dir,
    *,
    snapshot=None,
    analytics_dir=None,
    seed=None,
    model=None,
    dense=None,
    config=None,
    model_identity=None,
    reference_file=None,
):
    """Execute a benchmark under a run lock. Use a separate directory for changed inputs."""
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    config = Path(config or root / "configs/graphrag.yaml")
    options = yaml.safe_load(config.read_text(encoding="utf-8"))
    snapshot = Path(snapshot or root / options["snapshot"])
    analytics_dir = Path(analytics_dir or root / options["network_analysis"])
    output_dir.mkdir(parents=True, exist_ok=True)
    with file_lock(output_dir / ".benchmark.lock"):
        return _run(
            root,
            output_dir,
            snapshot,
            analytics_dir,
            seed if seed is not None else options["seed"],
            model,
            model_identity,
            dense,
            options,
            reference_file,
        )
