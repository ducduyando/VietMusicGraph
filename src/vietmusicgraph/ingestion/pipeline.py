"""The canonical source-record build and continuation workflow."""

import logging
import re
import subprocess
from pathlib import Path

from vietmusicgraph.core.config import PipelineConfig
from vietmusicgraph.core.io import atomic_json, file_lock, read_csv, read_json, sha256
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.competition import (
    add_competition_facts,
    add_sayhi_stages,
    seasons_from_seeds,
)
from vietmusicgraph.knowledge_graph.graph_repair import normalize_team_names, recover_partial_albums
from vietmusicgraph.knowledge_graph.identity_resolution import load_registry
from vietmusicgraph.knowledge_graph.programs import add_program_candidates
from vietmusicgraph.knowledge_graph.relationship_reconciliation import (
    album_audit,
    backfill_album_edges,
    reconcile_rap_teams,
)
from vietmusicgraph.knowledge_graph.schema import relationship_key
from vietmusicgraph.knowledge_graph.snapshot import export_run, read_preview

from .adapters.competition import cached_page, extract_program_candidates, page_matches_season
from .adapters.itunes import ITunesAdapter, PriorityStorefrontAdapter, RateLimiter
from .adapters.replay import SourceCheckpointReplay
from .adapters.wikipedia import WikipediaClient
from .crawler import DualSeedBFS
from .http import APIError, HTTPClient

LOG = logging.getLogger(__name__)


def _commit(root):
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _reference(path, root):
    return path.resolve().relative_to(root).as_posix() if path.resolve().is_relative_to(root) else path.name


def _compete(graph, registry, config, *, live):
    http = HTTPClient(request_budget=config.wiki_budget)
    clients = {}
    audit = []

    def get_page(title, lang="vi"):
        if lang not in {"vi", "en"}:
            raise ValueError("Unsupported Wikipedia edition")
        directories = [directory / lang for directory in config.wiki_replay_dirs]
        if lang == "vi":
            directories.extend(config.wiki_replay_dirs)
        page = cached_page(title, lang, directories)
        if page or not live:
            return page
        if lang not in clients:
            clients[lang] = WikipediaClient(
                api_url=f"https://{lang}.wikipedia.org/w/api.php",
                cache_dir=config.cache_dir / "wikipedia" / lang,
                http=http,
            )
        try:
            return clients[lang].page(title)
        except APIError as exc:
            LOG.warning("MediaWiki request failed (%s)", exc.category)
            return None

    rap = get_page("Rap Việt")
    sayhi = get_page('Anh trai "say hi" (mùa 1)')
    seasons = seasons_from_seeds(read_csv(config.competition_seeds))
    available = [
        season
        for season in seasons
        if (season.series_name == "Rap Việt" and rap) or (season.series_name == "Anh Trai Say Hi" and sayhi)
    ]
    add_competition_facts(graph, registry, available, rap, sayhi)
    if sayhi:
        season = next((season for season in available if season.series_name == "Anh Trai Say Hi"), None)
        if season:
            add_sayhi_stages(graph, registry, sayhi, season)
    if rap:
        stats, review = reconcile_rap_teams(graph, rap)
        audit.append({"source_url": rap.source_url, "stats": stats, "review": review})

    for seed in read_csv(config.competition_programs):
        if seed["source_status"] == "baseline_materialized":
            continue
        page = get_page(seed["page_title"], seed["wikipedia_language"])
        season = {"series": seed["series_name"], "season": seed["season"]}
        if page is None:
            audit.append({**season, "status": "source_unavailable"})
        elif not page_matches_season(page, seed):
            audit.append({**season, "status": "season_mismatch", "source_url": page.source_url})
        else:
            facts = extract_program_candidates(
                page, series_name=seed["series_name"], season=int(seed["season"])
            )
            stats, review, status = add_program_candidates(graph, registry, seed, facts)
            audit.append(
                {**season, "status": status, "source_url": page.source_url, "stats": stats, "review": review}
            )
    return audit


def _build_root(graph, parent):
    if parent:
        graph.nodes = {row["id"]: {**row, "run_id": graph.run_id} for row in parent["nodes"]}
        graph.edges = {relationship_key(row): {**row, "run_id": graph.run_id} for row in parent["edges"]}


def run_pipeline(
    *,
    root: Path,
    config_path: Path,
    run_id: str,
    source_mode: str,
    source_path: Path | None = None,
    output_dir: Path | None = None,
    seed: int | None = None,
    max_steps: int | None = None,
    parent_path: Path | None = None,
    collection_registry: Path | None = None,
    resume: bool = False,
    dry_run: bool = False,
) -> dict:
    root = root.resolve()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", run_id) or run_id.endswith("."):
        raise ValueError("Invalid run ID")
    if source_mode not in {"replay", "live"} or (source_mode == "replay") != (source_path is not None):
        raise ValueError("Replay requires --input; live mode uses source adapters")
    if collection_registry and (not parent_path or not source_path):
        raise ValueError("Collection recovery requires both a parent preview and replay records")
    config = PipelineConfig.load(config_path, root)
    destination = (output_dir or config.output_dir).resolve()
    directory = (destination / run_id).resolve()
    if directory.parent != destination:
        raise ValueError("Run directory escapes output directory")
    steps = config.max_steps if max_steps is None else max_steps
    if steps < 0:
        raise ValueError("Step budget must be nonnegative")
    parent = read_preview(parent_path) if parent_path else None
    if parent and parent["run_id"] == run_id:
        raise ValueError("Run ID must differ from its parent snapshot")
    policy = UsagePolicy.load(config.source_rights)
    if source_mode == "live":
        policy.require("itunes", "catalog_memory")
    source = read_json(source_path) if source_path else None
    if source is not None:
        adapter = SourceCheckpointReplay(source)
    registry = load_registry(
        read_csv(config.artist_seeds), read_csv(config.identity_locks), read_csv(config.identity_mappings)
    )
    inputs = [
        path
        for path in (
            config.artist_seeds,
            config.identity_locks,
            config.identity_mappings,
            config.role_overrides,
            config.competition_seeds,
            config.competition_programs,
            config.source_rights,
            source_path,
            parent_path,
            collection_registry,
        )
        if path
    ]
    parameters = {
        "configuration_path": _reference(config_path, root),
        "configuration_sha256": sha256(config_path),
        "seed": config.seed if seed is None else seed,
        "source_mode": source_mode,
        "inputs": [{"path": _reference(path, root), "sha256": sha256(path)} for path in inputs],
    }
    if dry_run:
        return {
            "id": run_id,
            "status": "dry_run",
            "configuration": parameters,
            "eligible_artist_ids": len(registry.by_id),
        }
    with file_lock(destination / ".locks" / f"{run_id.casefold()}.lock"):
        checkpoint = directory / "checkpoint.json"
        if (directory / "manifest.json").exists():
            raise FileExistsError("This run is complete. Choose a new run ID.")
        if directory.exists() and not resume:
            raise FileExistsError("Run directory already exists. Use --resume or a new run ID.")
        if resume and not checkpoint.is_file():
            raise FileNotFoundError("Run checkpoint not found")
        graph = RebuildGraph(run_id)
        code_commit = _commit(root)
        if resume:
            saved = read_json(checkpoint)
            if saved["parameters"] != parameters:
                raise ValueError("Checkpoint inputs or configuration changed")
            _build_root(graph, saved)
            bfs = DualSeedBFS(graph, registry, state=saved["bfs"], max_depth=config.max_depth)
            registry.review = saved["identity_review"]
            competition_audit = saved["competition_audit"]
        else:
            _build_root(graph, parent)
            competition_audit = []
            bfs = DualSeedBFS(graph, registry, max_depth=config.max_depth)
            configured = sorted(registry.by_id.values(), key=lambda row: int(row.get("priority") or 10000))
            for row in configured:
                bfs.enqueue(row["itunes_artist_id"], source="seed")

        if source_mode == "live":
            limiter = RateLimiter(config.cache_dir / "itunes-rate.state")
            http = HTTPClient(request_budget=config.request_budget, before_request=limiter.acquire)
            delegate = ITunesAdapter(
                http=http,
                limiter=limiter,
                policy=policy,
                cache_dir=config.cache_dir / "itunes",
                checkpoint=directory / "itunes_checkpoint.json",
                limit=200,
            )
            adapter = PriorityStorefrontAdapter(delegate, registry.locked_ids)

        def save():
            atomic_json(
                checkpoint,
                {
                    "parameters": parameters,
                    "bfs": bfs.state,
                    "nodes": list(graph.nodes.values()),
                    "edges": list(graph.edges.values()),
                    "identity_review": registry.review,
                    "competition_audit": competition_audit,
                },
            )

        if not resume:
            competition_audit = _compete(graph, registry, config, live=source_mode == "live")
            for row in graph.edges.values():
                if row["relation"] in {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN"} and row["source"].startswith(
                    "itunes:artist:"
                ):
                    bfs.enqueue(
                        row["source"].rsplit(":", 1)[-1],
                        source="competition",
                        path=[row["target"], row["source"]],
                    )
            save()
        for _ in range(steps):
            try:
                if not bfs.step(adapter):
                    break
            except APIError as exc:
                LOG.warning(
                    "Catalog step interrupted (%s); resume from the previous complete checkpoint",
                    exc.category,
                )
                return {"id": run_id, "status": "interrupted", "reason": exc.category}
            save()
        if bfs.state["frontier"]:
            return {"id": run_id, "status": "checkpointed", "frontier": len(bfs.state["frontier"])}
        if collection_registry:
            records = source["record_index"].values()
            audit, _, meta, tracks = album_audit(graph, records)
            backfill_album_edges(graph, audit, meta, tracks)
            recover_partial_albums(graph, read_csv(collection_registry), records)
            normalize_team_names(graph)
        override_review = []
        for row in read_csv(config.role_overrides):
            if not row.get("artist_id"):
                continue
            source_id, target_id, relation = row["artist_id"], row["song_id"], row["relation_type"]
            if (
                source_id not in graph.nodes
                or target_id not in graph.nodes
                or relation not in {"PERFORMED", "PRODUCED", "FEATURED_ON", "SONGWRITER_OF"}
                or not row.get("source_url")
                or not row.get("evidence")
                or row.get("validation_status") not in {"source_supported_candidate", "inferred_candidate"}
            ):
                override_review.append(
                    {"artist_id": source_id, "song_id": target_id, "status": "requires_review"}
                )
                continue
            graph.edge(
                source_id,
                relation,
                target_id,
                source_url=row["source_url"],
                source_record=f"override:{source_id}:{target_id}:{relation}",
                evidence=row["evidence"],
                attribution_method="role_override",
                validation_status=row["validation_status"],
                storage_rights="review_required",
            )
        graph.validate()
        if not graph.nodes:
            raise ValueError("No materialized graph records; inspect the source checkpoint and seed registry")
        preview = {
            "run_id": run_id,
            "scope": "fresh_rebuild_v1_private",
            "baseline_run_id": parent["run_id"] if parent else None,
            "nodes": list(graph.nodes.values()),
            "edges": list(graph.edges.values()),
            "is_fixture": bool(source and source.get("is_fixture") or parent and parent.get("is_fixture")),
        }
        references = sorted({row["source_url"] for row in graph.edges.values()})
        atomic_json(
            directory / "discovery_audit.json",
            {
                "coverage": bfs.state["coverage"],
                "paths": bfs.state["discovery_paths"],
                "identity_review": registry.review,
                "source_review": bfs.state["review"],
                "competition_audit": competition_audit,
                "override_review": override_review,
            },
        )
        manifest = export_run(
            directory,
            preview,
            configuration=parameters,
            sources=references,
            code_commit=code_commit,
            rights="private_preview_requires_source_rights_review",
        )
        return {"id": run_id, "status": "exported", "record_counts": manifest["record_counts"]}
