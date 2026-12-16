"""Command-line entry points for VietMusicGraph research operations."""

import argparse
import json
import logging
import os
from pathlib import Path

from .core.audit import audit_checkout
from .core.io import read_json
from .core.rights import UsageBlocked, UsagePolicy
from .ingestion.http import APIError
from .ingestion.pipeline import run_pipeline
from .knowledge_graph.neo4j import import_knowledge_graph, import_rebuild
from .knowledge_graph.neo4j_diagnostics import check_neo4j
from .knowledge_graph.snapshot import read_preview, summarize, verify_run


def _parser():
    parser = argparse.ArgumentParser(prog="vietmusicgraph")
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="project checkout used for relative paths"
    )
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="WARNING")
    commands = parser.add_subparsers(dest="command", required=True)
    integrate = commands.add_parser("integrate-atlas", help="build a private Atlas integration candidate")
    for option in ("baseline", "atlas", "output", "authorization"):
        integrate.add_argument(f"--{option}", type=Path, required=True)
    integrate.add_argument("--parent", type=Path)
    integrate.add_argument("--identities", type=Path)
    integrate.add_argument("--seed", type=int, default=20261216)
    integrate.add_argument("--revision", required=True)
    integrate.add_argument("--wikipedia-trial", action="store_true")
    atlas = commands.add_parser("expand-atlas", help="assemble a private preview from cached music sources")
    atlas.add_argument("--run-id", required=True)
    atlas.add_argument("--save", action="store_true")
    run = commands.add_parser("build", help="build or resume an evidence-labelled private graph preview")
    run.add_argument("--config", type=Path, default=Path("configs/pipeline.yaml"))
    run.add_argument("--run-id", required=True)
    run.add_argument("--source", choices=("replay", "live"), default="replay")
    run.add_argument("--input", type=Path, help="retained source-record checkpoint JSON")
    run.add_argument("--output-dir", type=Path)
    run.add_argument("--parent", type=Path, help="existing preview.json to extend using a new run ID")
    run.add_argument("--collection-registry", type=Path)
    run.add_argument(
        "--seed", type=int, help="record experiment seed; crawl order follows configured seed priority"
    )
    run.add_argument("--max-steps", type=int)
    run.add_argument("--resume", action="store_true")
    run.add_argument("--dry-run", action="store_true")
    baseline = commands.add_parser(
        "baseline", help="show recorded G0 evidence and optionally check a recovered preview"
    )
    baseline.add_argument("--input", type=Path)
    inspect = commands.add_parser(
        "inspect", help="validate preview or run manifest and report graph invariants"
    )
    inspect.add_argument("input", type=Path)
    correction = commands.add_parser("semantic-correction", help="build the G3 semantic candidate")
    correction.add_argument("--parent", type=Path, required=True)
    correction.add_argument("--output", type=Path, required=True)
    correction.add_argument("--credits", type=Path, required=True)
    correction.add_argument("--revision", required=True)
    commands.add_parser("audit", help="verify the recorded file decisions and migrated registry checksums")
    topic = commands.add_parser(
        "career-relations", help="build and evaluate the official music relationship layers"
    )
    topic.add_argument(
        "--source-root", type=Path, required=True, help="read-only workspace with the frozen corpus"
    )
    topic.add_argument("--output", type=Path, required=True, help="new local research output directory")
    topic.add_argument("--supplement", type=Path, help="checkpointed Wikimedia supplement directory")
    topic.add_argument("--facts", type=Path, help="source-checked factual notes YAML")
    news = commands.add_parser(
        "career-news", help="discover bibliography through Wikipedia references and Python RSS"
    )
    news.add_argument("--source-root", type=Path, required=True)
    news.add_argument("--output", type=Path, required=True)
    news.add_argument("--rss", action="store_true", help="also request the configured free official RSS feed")
    news.add_argument("--licensed-input", type=Path, help="local JSONL of explicitly authorized text or HTML")
    news.add_argument(
        "--infer-budget", type=int, help="process this many prepared windows with the local model"
    )
    news.add_argument("--topic-snapshot", type=Path, help="verified G2 snapshot for artist hints")
    topic.add_argument("--evaluate", action="store_true", help="evaluate a completed topic snapshot on CPU")
    topic.add_argument(
        "--infer-budget", type=int, help="run the pinned local topic model for this many new windows"
    )
    topic.add_argument("--integrate-from", type=Path, help="integrate checkpoints from a verified topic run")
    topic.add_argument("--general-extraction", type=Path, help="reuse a completed general extraction run")
    topic.add_argument("--previous-inference", type=Path, help="reuse compatible topic checkpoints")
    review = commands.add_parser("review", help="create or evaluate an evidence-locked manual sample")
    review.add_argument("action", choices=("create", "evaluate"))
    review.add_argument("--input", type=Path, required=True)
    review.add_argument("--output-dir", type=Path, required=True)
    review.add_argument("--seed", type=int, default=20261208)
    storage = commands.add_parser("neo4j", help="run a read-only diagnostic or import an authorized graph")
    storage.add_argument("action", choices=("check", "import"))
    storage.add_argument("--input", type=Path)
    storage.add_argument("--rights", type=Path, default=Path("configs/source_rights.yaml"))
    storage.add_argument("--database")
    from .workflows.dataset_preparation import add_commands

    add_commands(commands)
    from .workflows.research import add_command

    add_command(commands)
    return parser


def _neo4j(args, root):
    try:
        from dotenv import load_dotenv
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise ValueError("Install the neo4j extra") from exc
    load_dotenv(root / ".env", override=False)
    uri, user, password = (os.getenv(key) for key in ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD"))
    database = args.database or os.getenv("NEO4J_DATABASE", "neo4j")
    if args.action == "check":
        return check_neo4j(
            {"NEO4J_URI": uri, "NEO4J_USERNAME": user, "NEO4J_PASSWORD": password, "NEO4J_DATABASE": database}
        )
    if args.input is None or not all((uri, user, password)):
        raise ValueError("Import requires --input and Neo4j connection settings")
    source = root / args.input
    policy = UsagePolicy.load(root / args.rights)
    try:
        with GraphDatabase.driver(uri, auth=(user, password)) as driver:
            if source.is_dir():
                return import_knowledge_graph(driver, source, database=database, policy=policy)
            return import_rebuild(driver, read_preview(source), database=database, policy=policy)
    except (UsageBlocked, ValueError):
        raise
    except Exception as exc:
        raise ValueError(f"Neo4j operation failed ({type(exc).__name__})") from None


def main(argv=None):
    args = _parser().parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(name)s %(message)s")
    root = args.root.resolve()

    def path(value):
        return root / value if value is not None else None

    try:
        match args.command:
            case "integrate-atlas":
                from .workflows.atlas_integration import build

                result = build(
                    path(args.baseline),
                    path(args.atlas),
                    path(args.output),
                    path(args.authorization),
                    path(args.parent),
                    path(args.identities),
                    seed=args.seed,
                    revision=args.revision,
                    subset=args.wikipedia_trial,
                )
            case "expand-atlas":
                from .workflows.atlas_expand import expand

                result = expand(root, args.run_id, args.save)
            case "build":
                result = run_pipeline(
                    root=root,
                    config_path=path(args.config),
                    run_id=args.run_id,
                    source_mode=args.source,
                    source_path=path(args.input),
                    output_dir=path(args.output_dir),
                    seed=args.seed,
                    max_steps=args.max_steps,
                    parent_path=path(args.parent),
                    collection_registry=path(args.collection_registry),
                    resume=args.resume,
                    dry_run=args.dry_run,
                )
            case "baseline":
                result = read_json(root / "data/manifests/baseline_graph_manifest.json")
                candidate = path(args.input or Path(result["expected_local_path"]))
                if args.input or candidate.is_file():
                    preview = read_preview(candidate)
                    if preview["run_id"] != result["id"]:
                        arch = read_json(root / result["historical_manifest"])
                        if preview["run_id"] != arch["id"]:
                            raise ValueError("Input does not match the current or historical baseline run ID")
                        result = arch
                    result["observed_metrics"] = summarize(preview)
            case "semantic-correction":
                from .workflows.semantic_correction import build_semantic_correction

                result = build_semantic_correction(
                    path(args.parent), path(args.output), path(args.credits), revision=args.revision
                )
            case "inspect":
                target = path(args.input)
                result = verify_run(target) if target.is_dir() else summarize(read_preview(target))
            case "audit":
                result = audit_checkout(root)
            case "career-news":
                from .workflows.news_discovery import collect

                if args.infer_budget is not None:
                    from .workflows.career_inference import infer_topic

                    if args.topic_snapshot is None:
                        raise ValueError("Supply --topic-snapshot for news inference")
                    verify_run(path(args.topic_snapshot))
                    result = infer_topic(
                        root,
                        path(args.source_root),
                        path(args.output),
                        args.infer_budget,
                        snapshot=path(args.topic_snapshot),
                    )
                else:
                    result = collect(
                        root,
                        path(args.source_root),
                        path(args.output),
                        online=args.rss,
                        licensed_input=path(args.licensed_input),
                    )
            case "career-relations":
                from .ingestion.pipeline import _commit
                from .workflows.career_relations import run_topic

                if args.infer_budget is not None:
                    from .workflows.career_inference import infer_topic

                    result = infer_topic(
                        root,
                        path(args.source_root),
                        path(args.output),
                        args.infer_budget,
                        previous=path(args.previous_inference),
                    )
                elif args.integrate_from:
                    from .workflows.career_inference import integrate_topic_proposals

                    result = integrate_topic_proposals(
                        path(args.integrate_from),
                        path(args.output),
                        path(args.source_root),
                        supplement=path(args.supplement),
                        general=path(args.general_extraction),
                        code_commit=_commit(root),
                    )
                elif args.evaluate:
                    from .analytics.career_networks import measure_layers
                    from .evaluation.career_qa import evaluate_career_qa

                    out = path(args.output)
                    snapshot = out / "snapshots/G2"
                    verify_run(snapshot)
                    result = {
                        "layers": measure_layers(read_preview(snapshot / "preview.json"), out / "analysis"),
                        "qa": evaluate_career_qa(snapshot, out / "qa"),
                    }
                else:
                    result = run_topic(
                        path(args.source_root),
                        path(args.output),
                        code_commit=_commit(root),
                        supplement=path(args.supplement),
                        facts=path(args.facts),
                    )
            case "review":
                from .evaluation.review import create_review, evaluate_review

                preview = read_preview(path(args.input))
                if args.action == "create":
                    result = create_review(preview, path(args.output_dir), seed=args.seed)
                else:
                    result = evaluate_review(preview, path(args.output_dir))
            case "baseline-data" | "phase0" | "corpus" | "prepare" | "phase01":
                from .workflows.dataset_preparation import run_preparation

                result = run_preparation(root, args)
            case "research":
                from .workflows.research import run_research

                result = run_research(root, args)
            case "neo4j":
                result = _neo4j(args, root)
    except (OSError, ValueError, TypeError, KeyError, APIError, UsageBlocked) as exc:
        logging.getLogger(__name__).error("%s", exc)
        return 1
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return int(result.get("status") == "interrupted")


if __name__ == "__main__":
    raise SystemExit(main())
