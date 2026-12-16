"""Evaluate the full Atlas candidate without storing source records or model output."""

import argparse
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import yaml

import final_career_qa as qa
import final_career_sna as sna
from vietmusicgraph.analytics.network_analysis import _load_config, _scores
from vietmusicgraph.analytics.network_metrics import community_trials, topology_statistics
from vietmusicgraph.analytics.network_projection import project_artist_network
from vietmusicgraph.core.io import atomic_json, read_json, sha256 as file_hash
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings
from vietmusicgraph.evaluation.qa_benchmark import _setup
from vietmusicgraph.graphrag.repository import LocalGraphRepository
from vietmusicgraph.graphrag.service import GraphQA
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run
from vietmusicgraph.workflows.atlas_integration import merge
from vietmusicgraph.workflows.research_inputs import read_jsonl


def reuse_identical_model_requests(model):
    """Cache identical successful Qwen requests in RAM for this benchmark process."""
    generate = model.generate

    @lru_cache(maxsize=128)
    def cached(prompt, serialized_schema):
        return generate(prompt, json.loads(serialized_schema))

    def run(prompt, schema=None):
        # Copy the result because downstream code can attach method-specific fields.
        return dict(cached(prompt, json.dumps(schema)))

    model.generate = run


def evaluate(args, graph, digest):
    config = Path("configs/graphrag.yaml")
    options = yaml.safe_load(config.read_text(encoding="utf8"))
    old, dense = _setup(args.root, args.baseline, args.analytics, options, None)
    projected = project_artist_network(graph, options["eligibility"])
    cfg = _load_config(Path("configs/network_analysis.yaml"))
    _, _, partition, _ = community_trials(projected, cfg)
    ranks, _ = _scores(projected, cfg, partition)
    stats, _ = topology_statistics(projected)
    service = GraphQA(
        LocalGraphRepository(graph), old.text_index, {"artists": ranks, "statistics": stats}, dense=old.dense
    )
    prompt_path = Path("prompts/answer_generation/graph_qa.md")
    prompt = prompt_path.read_text(encoding="utf8")
    model = None
    methods = ("deterministic_graph_qa",)
    if args.phase == "model":
        if service.dense is None:
            raise RuntimeError(f"Dense index unavailable: {dense}")
        spec = yaml.safe_load(Path("configs/corpus_model.yaml").read_text(encoding="utf8"))
        spec.update(context_tokens=4096, timeout_seconds=90)
        model = inference_settings(Path.cwd(), spec["primary_model"], args.output / ".unused", spec)
        if model.metadata["revision"] != spec["primary_revision"]:
            raise ValueError("Unexpected model revision")
        model.cache = None
        reuse_identical_model_requests(model)
        methods = (*qa.METHODS, *qa.ABLATIONS)
    identity = {
        "candidate_sha256": digest,
        "questions_sha256": file_hash(args.questions),
        "config_sha256": file_hash(config),
        "prompt_sha256": file_hash(prompt_path),
        "methods": list(methods),
        "model": model.metadata if model else None,
    }
    receipt = args.output / (args.phase + "_progress.json")
    result = read_json(receipt) if receipt.exists() else {"identity": identity, "scores": {}}
    if result["identity"] != identity:
        raise ValueError("Existing aggregate checkpoint represents different inputs")
    progress = result["scores"]
    questions = read_jsonl(args.questions)
    for step, row in enumerate(questions):
        for method in methods:
            key = f"{step}:{method}"
            if key in progress:
                continue
            answer = qa.predict(service, model, row, method, None, prompt)
            metrics = qa.score(service, row, answer, method)
            progress[key] = {k: v for k, v in metrics.items() if k != "question_id"}
            atomic_json(receipt, result)
        print(args.phase, step + 1, "/", len(questions), flush=True)
    grouped = defaultdict(list)
    for row in progress.values():
        grouped[row["method"]].append(row)
    tables = [item for rows in grouped.values() for item in qa.summarize(rows, ("method",))]
    write_table(args.output / (args.phase + "_metrics.csv"), tables)
    by_hop = qa.summarize(list(progress.values()), ("method", "required_hops"))
    write_table(args.output / (args.phase + "_by_hop.csv"), by_hop)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("sna", "deterministic", "model"))
    for name in ("root", "baseline", "atlas", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--analytics", type=Path)
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--null-workers", type=int, default=1)
    args = parser.parse_args()
    if args.null_workers < 1:
        parser.error("--null-workers must be positive")
    for path in (args.baseline, args.atlas):
        verify_run(path)
    graph, _, _, _ = merge(
        read_preview(args.baseline / "preview.json"),
        read_preview(args.atlas / "preview.json"),
        "atlas-conditional",
        {},
    )
    digest = sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.phase == "sna":
        params = SimpleNamespace(
            g0=args.baseline, g2=args.atlas, output=args.output, config=Path("configs/network_analysis.yaml")
        )
        sna.run(
            params, candidate=graph, candidate_digest=digest, aggregates_only=True, null_workers=args.null_workers
        )
    else:
        evaluate(args, graph, digest)


if __name__ == "__main__":
    main()
