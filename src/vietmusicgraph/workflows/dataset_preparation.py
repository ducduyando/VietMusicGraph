"""CLI orchestration for recovery and Vietnamese text research."""

import logging
from pathlib import Path
import re

import yaml

from vietmusicgraph.core.io import atomic_json, file_lock, read_csv, read_json, sha256
from vietmusicgraph.core.recovery import recover_archive
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import (
    collect,
    collection_summary,
    recovered_pages,
    seed_registry,
)
from vietmusicgraph.evaluation.corpus_quality import export_corpus, verify_corpus
from vietmusicgraph.ingestion.pipeline import _commit
from vietmusicgraph.knowledge_graph.baseline import run_baseline
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run
from vietmusicgraph.visualization.dataset_figures import corpus_figures, graph_figures

LOG = logging.getLogger(__name__)


def add_commands(commands):
    for command, actions in (
        ("baseline-data", ("recover", "audit", "build", "run")),
        ("corpus", ("discover", "collect", "preprocess", "evaluate", "run")),
        ("prepare", ("run",)),
    ):
        legacy = {"baseline-data": ["phase0"], "prepare": ["phase01"]}
        parser = commands.add_parser(command, aliases=legacy.get(command, []))
        parser.set_defaults(preparation_command=command)
        parser.add_argument("action", choices=actions)
        parser.add_argument("--config", type=Path, default=Path("configs/dataset_preparation.yaml"))
        parser.add_argument("--run-id", required=True)
        parser.add_argument("--output-dir", type=Path, default=Path("data/runs"))
        parser.add_argument("--source", choices=("wikipedia", "recovered"), default="wikipedia")
        parser.add_argument("--max-documents", type=int)
        parser.add_argument("--request-budget", type=int)
        parser.add_argument("--seed", type=int)
        parser.add_argument("--resume", action="store_true")
        parser.add_argument("--dry-run", action="store_true")


def _progress(run, *, phase, graph=None, corpus=None, task=None, blockers=()):
    state = read_json(run / "corpus_checkpoint.json") if (run / "corpus_checkpoint.json").exists() else None
    collected = collection_summary(state) if state else {"discovered_urls": 0, "requests": 0, "statuses": {}}
    status = collected["statuses"]
    atomic_json(
        run / "progress.json",
        {
            "current_phase": phase,
            "current_task": task,
            "completed_tasks": [
                stage
                for stage, result in (("baseline", graph), ("corpus", corpus))
                if result and result.get("status") == "exported"
            ],
            "discovered_urls": collected["discovered_urls"],
            "successful_documents": status.get("collected", 0),
            "failed_documents": sum(
                value
                for key, value in status.items()
                if key not in {"pending", "collected", "duplicate_revision_url", "irrelevant"}
            ),
            "skipped_documents": status.get("duplicate_revision_url", 0) + status.get("irrelevant", 0),
            "pending_documents": status.get("pending", 0),
            "pending_outside_completed_target": corpus is not None and corpus.get("status") == "exported",
            "source_progress": {"wikipedia": collected},
            "last_successful_checkpoint": "corpus_checkpoint.json"
            if state
            else "phase0_checkpoint.json"
            if graph
            else None,
            "blockers": list(blockers),
        },
    )


def run_preparation(root, args):
    args.command = args.preparation_command
    config_path = root / args.config
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    run_id = args.run_id
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", run_id) or run_id.endswith("."):
        raise ValueError("Invalid run ID")
    destination = (root / args.output_dir).resolve()
    run = (destination / run_id).resolve()
    if run.parent != destination:
        raise ValueError("Run must remain inside the selected output directory")
    recovery = (root / cfg["recovery_dir"]).resolve()
    if not recovery.is_relative_to(root):
        raise ValueError("Recovery directory must stay in the project")
    seed = cfg["seed"] if args.seed is None else args.seed
    target = cfg["target_documents"] if args.max_documents is None else args.max_documents
    budget = cfg["wikipedia_requests"] if args.request_budget is None else args.request_budget
    if target < 1 or budget < 0:
        raise ValueError("Positive document target and nonnegative request budget are required")
    options = {
        "run_id": run_id,
        "config_sha256": sha256(config_path),
        "seed": seed,
        "source": args.source,
        "target_documents": target,
        "request_budget": budget,
    }
    if args.dry_run:
        return {"status": "dry_run", **options, "tasks": {args.command: args.action}}

    with file_lock(destination / ".locks" / f"{run_id.casefold()}-phase01.lock"):
        run.mkdir(parents=True, exist_ok=True)
        (run / "logs").mkdir(exist_ok=True)
        manifest_path = run / "run_manifest.json"
        if manifest_path.exists() and read_json(manifest_path)["options"] != options:
            raise ValueError("Run inputs changed; select a new run ID")
        if manifest_path.exists() and not args.resume and args.action == "run":
            raise FileExistsError("Run exists; use --resume")
        first_commit = _commit(root)
        if manifest_path.exists():
            first_commit = read_json(manifest_path)["code_commit_before_run"]
        atomic_json(
            manifest_path,
            {"options": options, "code_commit_before_run": first_commit, "status": "in_progress"},
        )
        return _execute(root, args, run, recovery, cfg, config_path, options, first_commit, manifest_path)


def _execute(root, args, run, recovery, cfg, config_path, options, first_commit, manifest_path):
    reports0 = root / "reports/baseline_graph"
    reports1 = root / "reports/text_corpus"
    reports1.mkdir(parents=True, exist_ok=True)
    seed = options["seed"]
    graph_result = corpus_result = None
    blockers = []
    if args.command in {"baseline-data", "prepare"}:
        _progress(run, phase=0, task="recover_and_audit")
        try:
            extraction = recover_archive(root, recovery, cfg["archive"])
            checkpoint = run / "phase0_checkpoint.json"
            if args.resume and checkpoint.exists() and args.action == "run":
                verify_run(root / "data/snapshots/G0")
                graph_result = read_json(checkpoint)
            else:
                graph_result = run_baseline(
                    root,
                    recovery / "extracted",
                    run,
                    reports0,
                    config_path,
                    extraction,
                    seed=seed,
                    action=args.action,
                )
            if graph_result["status"] == "exported":
                files = graph_figures(reports0 / "figures", read_json(reports0 / "graph_statistics.json"))
                atomic_json(reports0 / "figure_inventory.json", files)
        except (OSError, ValueError, ImportError) as exc:
            LOG.warning("Phase 0 stopped: %s", exc)
            blockers.append(f"phase0: {exc}")
            if not graph_result:
                graph_result = {"status": "blocked", "reason": str(exc)}
    if args.command in {"corpus", "prepare"}:
        _progress(run, phase=1, graph=graph_result, task="corpus", blockers=blockers)
        graph_path = root / "data/snapshots/G0/preview.json"
        graph = read_preview(graph_path) if graph_path.exists() else None
        seeds = seed_registry(root, graph)
        write_table(root / "data/processed/corpus_seed_registry.csv", seeds)
        if args.source == "wikipedia" and args.action in {"discover", "run"}:
            from vietmusicgraph.ingestion.adapters.news_discovery import discover_feeds

            survey_path = reports1 / "external_source_discovery.csv"
            if not survey_path.exists():
                survey, links = discover_feeds()
                write_table(survey_path, survey)
                write_table(
                    root / "data/processed/news_discovery_registry.csv",
                    links,
                    fields=("source", "url", "usage", "terms"),
                )
        if args.action == "discover":
            corpus_result = {"status": "discovered", "seed_count": len(seeds)}
        else:
            corpus_dir = root / "data/canonical/corpus"
            cache_exists = (corpus_dir / "manifest.json").exists()
            if cache_exists:
                current = verify_corpus(corpus_dir)
                if current["run_id"] != run.name:
                    raise FileExistsError("Existing canonical corpus belongs to another immutable run")
            if args.action in {"collect", "run"} and not cache_exists:
                pages = recovered_pages(recovery / "extracted")
                budget = options["request_budget"] if args.source == "wikipedia" else 0
                target = options["target_documents"]
                kwargs = {
                    "budget": budget,
                    "pace": cfg["min_request_interval"],
                    "rights_path": root / cfg["source_rights"],
                    "recovered": pages,
                }
                with file_lock(root / "data/cache/phase01-wikipedia.lock"):
                    if args.source == "recovered":
                        target = min(target, len({page.pageid for page, _, _ in pages.values()}))
                    collected = collect(root, run, seeds, target=target, **kwargs)
                    if budget > collected["requests"]:
                        collected = collect(
                            root, run, seeds, target=target + min(12, target // 10), gap=True, **kwargs
                        )
                atomic_json(
                    run / "error_summary.json",
                    {
                        key: value
                        for key, value in collected["statuses"].items()
                        if key not in {"pending", "collected"}
                    },
                )
                corpus_result = {"status": "collected", **collected}
            if args.action in {"preprocess", "evaluate", "run"} or cache_exists:
                if args.action == "evaluate" and not cache_exists:
                    raise ValueError("Corpus manifest missing; preprocess the completed collection first")
                corpus_result = export_corpus(
                    root,
                    run,
                    seeds,
                    graph,
                    seed=seed,
                    size=cfg["chunk_chars"],
                    overlap=cfg["chunk_overlap"],
                    config_path=config_path,
                    code_commit=first_commit,
                )
                if corpus_result["status"] == "exported":
                    atomic_json(reports1 / "corpus_statistics.json", corpus_result)
                    coverage = read_csv(corpus_dir / "entity_coverage.csv")
                    files = corpus_figures(reports1 / "figures", corpus_result, coverage)
                    atomic_json(reports1 / "figure_inventory.json", files)
    for stage, outcome in (("phase0", graph_result), ("corpus", corpus_result)):
        if outcome and outcome["status"] == "blocked":
            reason = outcome.get("reason", outcome.get("blocker", "Required artifacts unavailable"))
            message = f"{stage}: {reason}"
            if message not in blockers:
                blockers.append(message)
    result = {
        "status": "complete_with_limits" if blockers else "completed_requested_stages",
        "graph": graph_result,
        "corpus": corpus_result,
        "blockers": blockers,
    }
    _progress(
        run, phase="finished", graph=graph_result, corpus=corpus_result, task="finished", blockers=blockers
    )
    atomic_json(manifest_path, {"options": options, "code_commit_before_run": first_commit, **result})
    atomic_json(run / "logs/execution_status.json", result)
    return result
