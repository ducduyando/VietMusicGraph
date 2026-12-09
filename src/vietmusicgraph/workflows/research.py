"""Dependency-aware local execution and checksum-verified stage checkpoints."""

from argparse import ArgumentParser
from contextlib import nullcontext
from datetime import UTC, datetime
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, file_lock, read_json, sha256
from vietmusicgraph.ingestion.pipeline import _commit
from vietmusicgraph.workflows.research_inputs import preflight


DEPENDENCIES = {
    "preflight": (),
    "network_g0": ("preflight",),
    "model_benchmark": ("preflight",),
    "full_corpus_rules": ("preflight",),
    "model_extraction": ("preflight", "model_benchmark"),
    "graph_enrichment": ("full_corpus_rules",),
    "network_g2": ("graph_enrichment", "network_g0"),
    "qa_benchmark": ("preflight", "network_g0"),
    "qa_model_comparison": ("qa_benchmark", "model_benchmark"),
    "qa_enrichment_sensitivity": ("qa_benchmark", "network_g2"),
}
EVIDENCE_TASKS = {
    "application_demo": (),
    "annotation_preparation": ("preflight",),
    "revalidate_extraction": ("preflight",),
    "consolidate_extraction": ("preflight",),
    "extraction_protocol_benchmark": ("model_benchmark",),
    "heldout_extraction_benchmark": ("extraction_protocol_benchmark",),
    "network_projection_sensitivity": ("graph_enrichment",),
    "graphrag_benchmark": ("model_benchmark",),
    "production_graphrag_benchmark": ("model_benchmark", "network_g0"),
    "graphrag_language_challenge": ("network_g0",),
    "graphrag_model_language_challenge": ("network_g0", "model_benchmark"),
    "enrichment_qa_benchmark": ("graph_enrichment",),
    "enrichment_path_challenge": ("graph_enrichment",),
}
MODEL_TASKS = {
    "model_benchmark",
    "model_extraction",
    "extraction_protocol_benchmark",
    "heldout_extraction_benchmark",
    "qa_model_comparison",
    "graphrag_benchmark",
    "production_graphrag_benchmark",
    "graphrag_model_language_challenge",
}


def add_command(commands):
    parser: ArgumentParser = commands.add_parser(
        "research", help="Run the reproducible local research workflow"
    )
    parser.add_argument("action", choices=("run",))
    parser.add_argument("--config", type=Path, default=Path("configs/experiments.yaml"))
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--task", choices=tuple(DEPENDENCIES | EVIDENCE_TASKS), action="append")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--inference-budget", type=int, help="Maximum new window or QA method attempts in this invocation"
    )
    parser.add_argument(
        "--freeze-partial-extraction",
        action="store_true",
        help="Freeze a new G1/G2 lineage from completed windows",
    )


def _query_process(args):
    if not shutil.which(args[0]):
        return None
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=5, check=True)
        return result.stdout.strip() or result.stderr.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def hardware(root):
    if os.name == "nt":
        import ctypes

        class Memory(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_uint32),
                ("load", ctypes.c_uint32),
                ("total", ctypes.c_uint64),
                ("available", ctypes.c_uint64),
                ("reserved", ctypes.c_uint64 * 5),
            ]

        memory = Memory()
        memory.length = ctypes.sizeof(memory)
        okay = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
        total, available = (memory.total, memory.available) if okay else (None, None)
    else:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") if hasattr(os, "sysconf") else None
        available = None
    return {
        "os": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "cpu": platform.processor(),
        "ram_total_bytes": total,
        "ram_available_bytes": available,
        "project_disk_free_bytes": shutil.disk_usage(root).free,
        "nvidia": _query_process(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"]
        ),
        "python": platform.python_version(),
        "node": _query_process(["node", "--version"]),
        "ollama_installed": shutil.which("ollama") is not None,
        "neo4j": "local snapshot backend used",
        "frontend_toolchain": "Node + npm",
    }


def _artifact(root, path):
    return {"path": path.relative_to(root).as_posix(), "sha256": sha256(path)}


class Research:
    def __init__(
        self,
        root,
        run,
        cfg,
        previous_manifest,
        *,
        inference_budget=None,
        freeze_partial=False,
        explicit_tasks=(),
    ):
        self.root, self.run, self.cfg = root, run, cfg
        results = root / cfg["results_dir"]
        self.legacy_layout = bool(previous_manifest and "results_path" not in previous_manifest)
        self.out = results if self.legacy_layout else results / run.name
        self.snapshots = root / "data/snapshots" if self.legacy_layout else run / "snapshots"
        self.inference_budget = inference_budget
        self.freeze_partial = freeze_partial
        self.explicit_tasks = explicit_tasks

    def snapshot(self, name):
        return (self.root / "data/snapshots" if name == "G0" else self.snapshots) / name

    def metadata(self, key):
        return self.root / self.cfg[key]

    def output(self, key, name):
        return self.out / key / name

    def analytics_directory(self, stage):
        own = self.out / "network_analysis" / stage.lower()
        retained = self.root / self.cfg["results_dir"] / "network_analysis/g0"
        if (
            stage == "G0"
            and self.cfg.get("evidence_research")
            and not (own / "analysis_manifest.json").is_file()
        ):
            if (retained / "analysis_manifest.json").is_file():
                return retained
        return own

    def _selection(self):
        path = self.output("model_benchmark", "selected_model.json")
        return read_json(path) if path.is_file() else {"selected": None}

    def _model(self):
        from vietmusicgraph.evaluation.extraction_benchmark import inference_settings

        selected = self._selection().get("selected")
        if not selected:
            return None
        config = yaml.safe_load(self.metadata("model_benchmark").read_text(encoding="utf-8"))
        model = inference_settings(
            self.root, selected["model"], self.root / "data/cache/model_responses", config
        )
        if model.metadata["revision"] != selected["revision"]:
            raise ValueError("Installed revision differs from frozen selection")
        return model

    def network(self, stage, result_dir):
        from vietmusicgraph.analytics.network_analysis import run_network_analysis

        path = self.out / "network_analysis" / result_dir
        candidate = self.analytics_directory(stage)
        if candidate != path:
            try:
                metrics = run_network_analysis(
                    self.snapshot(stage), candidate, self.metadata("network_analysis")
                )
            except (OSError, ValueError):
                pass
            else:
                return metrics, [candidate / "analysis_summary.json", candidate / "analysis_manifest.json"]
        report_path = self.root / "reports/network_analysis" if self.legacy_layout else path / "reports"
        return run_network_analysis(
            self.snapshot(stage),
            path,
            self.metadata("network_analysis"),
            reports_dir=report_path if stage == "G0" else None,
            comparison_dir=self.analytics_directory("G0") if stage == "G2" else None,
        ), [path / "analysis_summary.json", path / "analysis_manifest.json"]

    def execute(self, task):
        match task:
            case "application_demo":
                from vietmusicgraph.workflows.demo_data import prepare_demo

                out = self.out / "application_demo"
                return prepare_demo(
                    self.root,
                    self.run,
                    out,
                    self.metadata("network_analysis"),
                    code_commit=_commit(self.root),
                ), [out / "demo_manifest.json"]
            case "preflight":
                return preflight(self.root, self.run), [self.run / "input_preflight.json"]
            case "network_g0":
                return self.network("G0", "g0")
            case "network_g2":
                return self.network("G2", "g2")
            case "model_benchmark":
                from vietmusicgraph.evaluation.extraction_benchmark import (
                    inference_settings,
                    run_model_benchmark,
                )

                checkpoint = self.output("model_benchmark", "selected_model.json")
                table = self.output("model_benchmark", "model_comparison.csv")
                if checkpoint.is_file() and table.is_file() and read_json(checkpoint)["selected"]:
                    result = read_json(checkpoint)
                else:
                    config = yaml.safe_load(self.metadata("model_benchmark").read_text(encoding="utf-8"))
                    if primary := config.get("primary_model"):
                        model = inference_settings(
                            self.root, primary, self.root / "data/cache/model_responses", config
                        )
                        if model.metadata["revision"] != config["primary_revision"]:
                            raise ValueError("Installed revision differs from pinned primary model")
                        result = {"status": "PASS", "selected": model.metadata, "selection": "pinned"}
                        atomic_json(checkpoint, result)
                        return result, [checkpoint]
                    result = run_model_benchmark(
                        self.root, checkpoint.parent, self.metadata("model_benchmark")
                    )
                return result, [checkpoint, table]
            case "extraction_protocol_benchmark":
                from vietmusicgraph.evaluation.extraction_benchmark import benchmark_extraction_protocols

                out = self.out / task
                manifest, table = out / "protocol_manifest.json", out / "protocol_comparison.csv"
                config = yaml.safe_load(self.metadata("model_benchmark").read_text(encoding="utf-8"))
                if pinned := config.get("extraction_protocol"):
                    result = {"status": "PASS", "selected_protocol": pinned, "selection": "pinned"}
                    atomic_json(manifest, result)
                    return result, [manifest]
                if manifest.is_file() and table.is_file() and task not in self.explicit_tasks:
                    return read_json(manifest), [manifest, table]
                model = self._model()
                if not model:
                    return {"status": "BLOCKED", "reason": "No measured model selection"}, []
                metrics = benchmark_extraction_protocols(
                    self.root, out, self.metadata("model_benchmark"), model
                )
                return metrics, [manifest, table]
            case "heldout_extraction_benchmark":
                from vietmusicgraph.enrichment.music_extraction import Dictionary
                from vietmusicgraph.evaluation.extraction_benchmark import (
                    build_silver,
                    compare_heldout_checkpoints,
                    heldout_variants,
                )
                from vietmusicgraph.core.tables import write_table

                model = self._model()
                if not model:
                    return {"status": "BLOCKED", "reason": "No measured model selection"}, []
                where = self.out / task
                graph = read_json(self.snapshot("G0") / "preview.json")
                dictionary = Dictionary(graph)
                refs, _ = build_silver(self.root, where / "silver", graph, dictionary)
                config = yaml.safe_load(self.metadata("model_benchmark").read_text(encoding="utf-8"))
                rows = heldout_variants(
                    self.root,
                    where / "predictions",
                    config,
                    model,
                    dictionary,
                    refs,
                    new_sample_budget=max(1, self.inference_budget // 3) if self.inference_budget else None,
                )
                write_table(where / "method_comparison.csv", rows)
                metrics = {
                    "status": "PASS"
                    if all(row.get("returned", row["attempted"]) == rows[0]["attempted"] for row in rows)
                    else "PARTIAL",
                    "scope": "positive_silver",
                    "methods": rows,
                    **compare_heldout_checkpoints(self.root, where),
                }
                atomic_json(where / "evaluation_summary.json", metrics)
                return metrics, [where / "method_comparison.csv", where / "evaluation_summary.json"]
            case "full_corpus_rules" | "model_extraction":
                from vietmusicgraph.enrichment.extraction_workflow import run_extraction

                baseline = task == "full_corpus_rules"
                where = self.out / ("initial_extraction" if baseline else "extraction_validated")
                summary = where / "extraction_summary.json"
                selection = self._selection()
                protocol_file = self.out / "extraction_protocol_benchmark/protocol_manifest.json"
                protocol = (
                    read_json(protocol_file)["selected_protocol"] if protocol_file.is_file() else "joint"
                )
                metrics = read_json(summary) if summary.is_file() else {}
                sealed_slice = (
                    self.freeze_partial
                    and task not in self.explicit_tasks
                    and metrics.get("model_windows_returned")
                )
                if not metrics or (
                    not baseline
                    and not sealed_slice
                    and selection.get("selected")
                    and (
                        not metrics.get("model_schema_valid_chunks")
                        or metrics.get("model_windows_returned", 0) < metrics.get("model_windows_planned", 0)
                    )
                ):
                    metrics = run_extraction(
                        self.root,
                        where,
                        self.metadata("model_benchmark"),
                        selection=None if baseline else selection,
                        heldout=not baseline and not self.cfg.get("evidence_research"),
                        protocol=protocol,
                        new_window_budget=self.inference_budget,
                    )
                return {
                    **metrics,
                    "status": "PASS"
                    if baseline
                    or (
                        metrics["model_schema_valid_chunks"]
                        and metrics.get("model_valid_windows", 0) == metrics.get("model_windows_planned", 0)
                    )
                    else "PARTIAL",
                }, [
                    summary,
                    where / "entity_extraction/evaluation_metrics.json",
                    where / "relation_extraction/extracted_relations.jsonl",
                    *(
                        p
                        for p in (
                            where / "relation_extraction/candidate_relations.jsonl",
                            where / "entity_extraction/entity_predictions.jsonl",
                        )
                        if p.is_file()
                    ),
                ]
            case "graph_enrichment":
                from vietmusicgraph.enrichment.graph_integration import run_enrichment

                path = self.out / "graph_enrichment"
                source = self.out / "initial_extraction/relation_extraction/extracted_relations.jsonl"
                entities = None
                if self.cfg.get("evidence_research"):
                    directory = self.out / "extraction_validated"
                    summary = read_json(directory / "extraction_summary.json")
                    if not summary["model_windows_returned"] or (
                        not self.freeze_partial
                        and not self.cfg.get("consolidation_extractions")
                        and not self.cfg.get("replay_extraction")
                        and summary["model_windows_returned"] < summary["model_windows_planned"]
                    ):
                        return {
                            "status": "BLOCKED",
                            "reason": "Finish the planned inference windows before freezing derived snapshots",
                        }, []
                    source = directory / "relation_extraction/candidate_relations.jsonl"
                    entities = directory / "entity_extraction/entity_predictions.jsonl"
                value = run_enrichment(
                    self.root,
                    path,
                    self.metadata("graph_enrichment"),
                    source,
                    self.run.name,
                    code_commit=_commit(self.root),
                    snapshot_dir=None if self.legacy_layout else self.snapshots,
                    entities_path=entities,
                )
                return value, [
                    path / "graph_quality_metrics.json",
                    self.snapshot("G2") / "manifest.json",
                ]
            case "consolidate_extraction":
                from vietmusicgraph.enrichment.extraction_workflow import consolidate_evidence

                out = self.out / "extraction_validated"
                sources = [self.root / path for path in self.cfg["consolidation_extractions"]]
                value = consolidate_evidence(self.root, sources, out)
                return value, [
                    out / "extraction_summary.json",
                    out / "relation_extraction/candidate_relations.jsonl",
                    out / "entity_extraction/entity_predictions.jsonl",
                ]
            case "revalidate_extraction":
                from vietmusicgraph.enrichment.extraction_workflow import replay_evidence

                source_run = self.cfg.get("replay_extraction")
                if not source_run or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", source_run):
                    return {"status": "BLOCKED", "reason": "Configure a frozen extraction run to replay"}, []
                original = self.out.parent / source_run / "extraction_validated"
                out = self.out / "extraction_validated"
                value = replay_evidence(
                    self.root, original, out, recover_spans=self.cfg.get("quote_anchored_span_replay", False)
                )
                return value, [
                    out / "extraction_summary.json",
                    out / "entity_extraction/entity_predictions.jsonl",
                    out / "relation_extraction/candidate_relations.jsonl",
                ]
            case "annotation_preparation":
                from vietmusicgraph.evaluation.annotation_queue import prepare_annotations

                out = self.out / "annotation_preparation"
                metrics = prepare_annotations(self.root, out, seed=self.cfg["seed"])
                return metrics, [out / "annotation_manifest.json", out / "review_queue.csv"]
            case "network_projection_sensitivity" | "enrichment_qa_benchmark" | "enrichment_path_challenge":
                snapshots = {
                    "g0": self.snapshot("G0"),
                    "previous_g2": self.root / "data/snapshots/G2",
                    "improved_g2": self.snapshot("G2"),
                }
                out = self.out / task
                if task == "network_projection_sensitivity":
                    from vietmusicgraph.analytics.projection_sensitivity import run_projection_sensitivity

                    metrics = run_projection_sensitivity(snapshots, out, seed=self.cfg["seed"])
                    return metrics, [out / "analysis_manifest.json", out / "projection_sensitivity.csv"]
                from vietmusicgraph.evaluation.enrichment_questions import enrichment_questions

                metrics = enrichment_questions(
                    snapshots, out, include_multi_hop=task == "enrichment_path_challenge"
                )
                return metrics, [out / "benchmark_manifest.json", out / "enrichment_answerability.csv"]
            case "graphrag_language_challenge" | "graphrag_model_language_challenge":
                from vietmusicgraph.evaluation.language_challenge import run_language_challenge
                from vietmusicgraph.graphrag.service import GraphQA

                snapshot, analytics = self.snapshot("G0"), self.analytics_directory("G0")
                out = self.out / task
                use_model = task == "graphrag_model_language_challenge"
                model = self._model() if use_model else None
                if use_model and model is None:
                    return {"status": "BLOCKED", "reason": "No measured model selection"}, []
                metrics = run_language_challenge(
                    GraphQA.from_paths(snapshot, analytics_dir=analytics),
                    self.root / "data/benchmarks/graphrag_language_challenge.jsonl",
                    self.root / self.cfg["results_dir"] / "graphrag/benchmark_questions.jsonl",
                    snapshot / "manifest.json",
                    analytics / "analysis_manifest.json",
                    out,
                    model=model,
                )
                outputs = [out / "benchmark_manifest.json", out / "language_challenge_comparison.csv"]
                if use_model:
                    outputs.append(out / "language_planning_metrics.csv")
                return metrics, outputs
            case "production_graphrag_benchmark":
                from vietmusicgraph.evaluation.production_graphrag import run_production_qa

                model = self._model()
                if model is None:
                    return {"status": "BLOCKED", "reason": "No verified model selection"}, []
                out = self.out / task
                result = run_production_qa(
                    self.root,
                    out,
                    self.metadata("graphrag"),
                    model,
                    self.analytics_directory("G0"),
                    self.root / self.cfg["results_dir"] / "graphrag/benchmark_questions.jsonl",
                    limit=self.cfg.get("fair_qa_questions", 85),
                    budget=self.inference_budget,
                )
                return result, [
                    out / name
                    for name in (
                        "summary.json",
                        "method_comparison.csv",
                        "execution_modes.csv",
                        "paired_bootstrap.csv",
                    )
                ]
            case "graphrag_benchmark":
                from vietmusicgraph.evaluation.fair_graphrag import run_fair_qa

                model = self._model()
                if not model:
                    return {"status": "BLOCKED", "reason": "No measured model selection"}, []
                out = self.out / task
                root_results = self.root / self.cfg["results_dir"]
                metrics = run_fair_qa(
                    self.root,
                    out,
                    self.metadata("graphrag"),
                    model,
                    root_results / "network_analysis/g0",
                    root_results / "graphrag/benchmark_questions.jsonl",
                    limit=self.cfg.get("fair_qa_questions", 44),
                    calls=self.inference_budget or self.cfg.get("fair_qa_calls_per_run", 0),
                )
                return metrics, [
                    p
                    for p in (out / "benchmark_summary.json", out / "graphrag_method_comparison.csv")
                    if p.is_file()
                ]
            case "qa_benchmark" | "qa_model_comparison" | "qa_enrichment_sensitivity":
                from vietmusicgraph.evaluation.qa_benchmark import run_qa_benchmark

                enriched = task == "qa_enrichment_sensitivity"
                generator = task == "qa_model_comparison"
                if generator and not self.cfg["generation_baselines"]:
                    return {"status": "SKIPPED", "reason": "Generation disabled in config"}, []
                model = self._model() if generator else None
                if generator and not model:
                    return {"status": "BLOCKED", "reason": "No selected local model"}, []
                directory = self.out / (
                    "graphrag_model" if generator else "graphrag_g2" if enriched else "graphrag"
                )
                value = run_qa_benchmark(
                    self.root,
                    directory,
                    analytics_dir=self.analytics_directory("G2" if enriched else "G0"),
                    snapshot=self.snapshot("G2") if enriched else None,
                    reference_file=self.out / "graphrag/benchmark_questions.jsonl" if enriched else None,
                    seed=self.cfg["seed"],
                    config=self.metadata("graphrag"),
                    model=model.answer if model else None,
                    model_identity=model.metadata if model else None,
                )
                return value, [
                    directory / name
                    for name in (
                        "experiment_manifest.json",
                        "overall_metrics.csv",
                        "method_comparison.csv",
                        "benchmark_summary.json",
                        "benchmark_state.json",
                        "evaluation_summary.json",
                    )
                    if (directory / name).is_file()
                ]
        raise ValueError(f"Unknown task {task}")


def _plan(selected, dependencies):
    requested = set(selected or dependencies)
    ordered = []
    visited = set()

    def expand(task):
        if task in visited:
            return
        for requirement in dependencies[task]:
            expand(requirement)
        visited.add(task)
        ordered.append(task)

    for task in dependencies:
        if task in requested:
            expand(task)
    return ordered


def run_research(root, args):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", args.run_id) or args.run_id.endswith("."):
        raise ValueError("Invalid research run ID")
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if args.inference_budget is not None and args.inference_budget < 1:
        raise ValueError("Inference budget must be positive")
    run = root / "data/runs" / args.run_id
    dependencies = dict(DEPENDENCIES)
    if config.get("evidence_research"):
        dependencies["model_extraction"] = ("preflight", "extraction_protocol_benchmark")
        dependencies["graph_enrichment"] = (
            ("consolidate_extraction",)
            if config.get("consolidation_extractions")
            else ("revalidate_extraction",)
            if config.get("replay_extraction")
            else ("model_extraction",)
        )
        dependencies.update(EVIDENCE_TASKS)
        if not config.get("consolidation_extractions"):
            if args.task and "consolidate_extraction" in args.task:
                raise ValueError("Configure extraction sources for consolidation")
            del dependencies["consolidate_extraction"]
        if not args.task:
            del dependencies["graphrag_model_language_challenge"]
            if not (root / "data/benchmarks/graphrag_language_challenge.jsonl").is_file():
                del dependencies["graphrag_language_challenge"]
    elif args.task and any(task in EVIDENCE_TASKS for task in args.task):
        raise ValueError("Use configs/evidence_experiments.yaml for the evidence research tasks")
    plan = _plan(args.task, dependencies)
    repro = f"vietmusicgraph research run --config {args.config.as_posix()} --run-id {args.run_id}"
    if args.inference_budget:
        repro += f" --inference-budget {args.inference_budget}"
    if args.freeze_partial_extraction:
        repro += " --freeze-partial-extraction"
    if args.dry_run:
        return {"status": "dry_run", "tasks": plan, "dependencies": dependencies, "command": repro}
    state_path = run / "task_status.json"
    with file_lock(run / ".research.lock"):
        if state_path.exists() and not args.resume:
            raise FileExistsError("Research run already exists; use --resume")
        state = read_json(state_path) if state_path.exists() else {}
        config_sha = sha256(config_path)
        manifest_path = run / "run_manifest.json"
        previous_manifest = read_json(manifest_path) if manifest_path.exists() else {}
        if previous_manifest and previous_manifest["config_sha256"] != config_sha:
            raise ValueError("Existing research run uses another experiment config")
        atomic_json(run / "execution_plan.json", {"tasks": plan, "dependencies": dependencies})
        profile = hardware(root)
        atomic_json(run / "hardware_profile.json", profile)
        workflow = Research(
            root,
            run,
            config,
            previous_manifest,
            inference_budget=args.inference_budget,
            freeze_partial=args.freeze_partial_extraction,
            explicit_tasks=tuple(args.task or ()),
        )
        inputs = [_artifact(root, config_path)]
        inputs.extend(
            _artifact(root, root / config[key])
            for key in ("model_benchmark", "graph_enrichment", "network_analysis", "graphrag")
        )
        for task in plan:
            previous = state.get(task, {})
            task_inputs = inputs + [
                out for parent in dependencies[task] for out in state.get(parent, {}).get("outputs", [])
            ]
            if task in {"graphrag_language_challenge", "graphrag_model_language_challenge"}:
                task_inputs += [
                    _artifact(root, path)
                    for path in (
                        root / "data/benchmarks/graphrag_language_challenge.jsonl",
                        root / config["results_dir"] / "graphrag/benchmark_questions.jsonl",
                    )
                    if path.is_file()
                ]
            if (
                task != "preflight"
                and previous.get("status") == "PASS"
                and previous.get("inputs") == task_inputs
                and all(
                    (root / item["path"]).is_file() and sha256(root / item["path"]) == item["sha256"]
                    for item in previous.get("outputs", [])
                )
            ):
                continue
            missing = [
                key
                for key in dependencies[task]
                if state.get(key, {}).get("status") not in {"PASS", "PARTIAL"}
            ]
            entry = {
                "status": "RUNNING",
                "inputs": task_inputs,
                "configuration": config_path.relative_to(root).as_posix(),
                "reproduction": f"{repro} --task {task} --resume",
            }
            state[task] = entry
            atomic_json(state_path, state)
            if missing:
                entry.update(status="BLOCKED", reason=f"Missing prerequisites: {', '.join(missing)}")
            else:
                try:
                    guard = (
                        file_lock(root / "data/cache/ollama-inference.lock", timeout=3600)
                        if task in MODEL_TASKS
                        else nullcontext()
                    )
                    with guard:
                        metrics, paths = workflow.execute(task)
                    status = metrics.get("status", "PASS")
                    if status not in {"PASS", "FAIL", "PARTIAL", "SKIPPED", "BLOCKED"}:
                        status = "PASS"
                    entry.update(status=status, metrics=metrics, outputs=[_artifact(root, p) for p in paths])
                except (ImportError, FileNotFoundError, requests.RequestException) as exc:
                    entry.update(status="BLOCKED", reason=f"{type(exc).__name__}: {exc}")
                except Exception as exc:
                    entry.update(status="FAIL", reason=f"{type(exc).__name__}: {exc}")
            atomic_json(state_path, state)
        statuses = {key: value["status"] for key, value in state.items()}
        status = (
            "completed_with_limits" if any(value != "PASS" for value in statuses.values()) else "completed"
        )
        manifest = {
            "run_id": args.run_id,
            "status": status,
            "updated_at": datetime.now(UTC).isoformat(),
            "code_commit_before_run": previous_manifest.get("code_commit_before_run") or _commit(root),
            "config_sha256": config_sha,
            "seed": config["seed"],
            "task_status": statuses,
            "reproduction": repro,
        }
        if not workflow.legacy_layout:
            manifest["results_path"] = workflow.out.relative_to(root).as_posix()
            manifest["derived_snapshots_path"] = workflow.snapshots.relative_to(root).as_posix()
        atomic_json(manifest_path, manifest)
        return manifest
