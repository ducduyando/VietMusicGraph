"""Dependency-aware local execution and checksum-verified stage checkpoints."""

from argparse import ArgumentParser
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


def add_command(commands):
    parser: ArgumentParser = commands.add_parser(
        "research", help="Run the reproducible local research workflow"
    )
    parser.add_argument("action", choices=("run",))
    parser.add_argument("--config", type=Path, default=Path("configs/experiments.yaml"))
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--task", choices=tuple(DEPENDENCIES), action="append")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")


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
    def __init__(self, root, run, cfg, previous_manifest):
        self.root, self.run, self.cfg = root, run, cfg
        results = root / cfg["results_dir"]
        self.legacy_layout = bool(previous_manifest and "results_path" not in previous_manifest)
        self.out = results if self.legacy_layout else results / run.name
        self.snapshots = root / "data/snapshots" if self.legacy_layout else run / "snapshots"

    def snapshot(self, name):
        return (self.root / "data/snapshots" if name == "G0" else self.snapshots) / name

    def metadata(self, key):
        return self.root / self.cfg[key]

    def output(self, key, name):
        return self.out / key / name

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
        report_path = self.root / "reports/network_analysis" if self.legacy_layout else path / "reports"
        return run_network_analysis(
            self.snapshot(stage),
            path,
            self.metadata("network_analysis"),
            reports_dir=report_path if stage == "G0" else None,
            comparison_dir=self.out / "network_analysis/g0" if stage == "G2" else None,
        ), [path / "analysis_summary.json", path / "analysis_manifest.json"]

    def execute(self, task):
        match task:
            case "preflight":
                return preflight(self.root, self.run), [self.run / "input_preflight.json"]
            case "network_g0":
                return self.network("G0", "g0")
            case "network_g2":
                return self.network("G2", "g2")
            case "model_benchmark":
                from vietmusicgraph.evaluation.extraction_benchmark import run_model_benchmark

                checkpoint = self.output("model_benchmark", "selected_model.json")
                table = self.output("model_benchmark", "model_comparison.csv")
                if checkpoint.is_file() and table.is_file() and read_json(checkpoint)["selected"]:
                    result = read_json(checkpoint)
                else:
                    result = run_model_benchmark(
                        self.root, checkpoint.parent, self.metadata("model_benchmark")
                    )
                return result, [checkpoint, table]
            case "full_corpus_rules" | "model_extraction":
                from vietmusicgraph.enrichment.extraction_workflow import run_extraction

                baseline = task == "full_corpus_rules"
                where = self.out / ("initial_extraction" if baseline else "extraction_validated")
                summary = where / "extraction_summary.json"
                selection = self._selection()
                metrics = read_json(summary) if summary.is_file() else {}
                if not metrics or (
                    not baseline
                    and selection.get("selected")
                    and not metrics.get("model_schema_valid_chunks")
                ):
                    metrics = run_extraction(
                        self.root,
                        where,
                        self.metadata("model_benchmark"),
                        selection=None if baseline else selection,
                        heldout=not baseline,
                    )
                return {
                    **metrics,
                    "status": "PASS" if baseline or metrics["model_schema_valid_chunks"] else "PARTIAL",
                }, [
                    summary,
                    where / "entity_extraction/evaluation_metrics.json",
                    where / "relation_extraction/extracted_relations.jsonl",
                ]
            case "graph_enrichment":
                from vietmusicgraph.enrichment.graph_integration import run_enrichment

                path = self.out / "graph_enrichment"
                source = self.out / "initial_extraction/relation_extraction/extracted_relations.jsonl"
                value = run_enrichment(
                    self.root,
                    path,
                    self.metadata("graph_enrichment"),
                    source,
                    self.run.name,
                    code_commit=_commit(self.root),
                    snapshot_dir=None if self.legacy_layout else self.snapshots,
                )
                return value, [
                    path / "graph_quality_metrics.json",
                    self.snapshot("G2") / "manifest.json",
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
                    analytics_dir=self.out / ("network_analysis/g2" if enriched else "network_analysis/g0"),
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


def _plan(selected):
    tasks = set(selected or DEPENDENCIES)

    def expand(task):
        for requirement in DEPENDENCIES[task]:
            tasks.add(requirement)
            expand(requirement)

    for task in tuple(tasks):
        expand(task)
    return [task for task in DEPENDENCIES if task in tasks]


def run_research(root, args):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", args.run_id) or args.run_id.endswith("."):
        raise ValueError("Invalid research run ID")
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    run = root / "data/runs" / args.run_id
    plan = _plan(args.task)
    repro = f"vietmusicgraph research run --config {args.config.as_posix()} --run-id {args.run_id}"
    if args.dry_run:
        return {"status": "dry_run", "tasks": plan, "dependencies": DEPENDENCIES, "command": repro}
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
        atomic_json(run / "execution_plan.json", {"tasks": plan, "dependencies": DEPENDENCIES})
        profile = hardware(root)
        atomic_json(run / "hardware_profile.json", profile)
        workflow = Research(root, run, config, previous_manifest)
        inputs = [_artifact(root, config_path)]
        inputs.extend(
            _artifact(root, root / config[key])
            for key in ("model_benchmark", "graph_enrichment", "network_analysis", "graphrag")
        )
        for task in plan:
            previous = state.get(task, {})
            task_inputs = inputs + [
                out for parent in DEPENDENCIES[task] for out in state.get(parent, {}).get("outputs", [])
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
                for key in DEPENDENCIES[task]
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
