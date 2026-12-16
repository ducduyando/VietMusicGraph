"""Loopback-only, in-memory access to the published expanded research candidate."""

from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Lock

from vietmusicgraph.analytics.network_analysis import _load_config, _scores
from vietmusicgraph.analytics.network_metrics import community_trials, topology_statistics
from vietmusicgraph.analytics.network_projection import project_artist_network
from vietmusicgraph.core.io import read_json
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run
from vietmusicgraph.workflows.atlas_integration import merge


NAME = "expanded_research"
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
VIEW_LOCK = Lock()
ANALYSIS_LOCK = Lock()


def enabled():
    return bool(os.getenv("VMG_APP_EXPANDED_ATLAS"))


def local_authority(authority):
    from urllib.parse import urlsplit

    try:
        url = urlsplit(authority)
        return url.hostname in LOOPBACK and url.username is None
    except ValueError:
        return False


@lru_cache(maxsize=1)
def preview():
    from .views import OFFICIAL_PATH, ROOT

    if not enabled():
        raise FileNotFoundError("Expanded research snapshot is not configured")
    atlas = Path(os.environ["VMG_APP_EXPANDED_ATLAS"]).resolve()
    policy = UsagePolicy.load(ROOT / "configs/source_rights.yaml")
    policy.require("itunes", "catalog_memory")
    policy.require("wikipedia", "catalog_memory")
    for path in (OFFICIAL_PATH, atlas):
        verify_run(path)
    graph, _, _, _ = merge(
        read_preview(OFFICIAL_PATH / "preview.json"),
        read_preview(atlas / "preview.json"),
        "atlas-conditional",
        {},
    )
    expected = read_json(ROOT / "reports/consolidation/expanded_manifest.json")["candidate_sha256"]
    actual = sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if actual != expected:
        raise ValueError("Expanded research snapshot differs from the published candidate")
    return graph


@lru_cache(maxsize=1)
def _view():
    from .views import SnapshotView

    return SnapshotView.from_preview(
        NAME, {"id": preview()["run_id"], "source_rights_status": "Local research in memory"}, preview()
    )


def view():
    with VIEW_LOCK:
        return _view()


@lru_cache(maxsize=4)
def _analysis(policy, snapshot):
    from .final_network import edges_from_preview
    from .views import ROOT
    from . import neo4j_primary

    graph = neo4j_primary.preview() if snapshot == neo4j_primary.NAME else preview()
    network = project_artist_network(graph, policy)
    cfg = _load_config(ROOT / "configs/network_analysis.yaml")
    trials, stability, partition, _ = community_trials(network, cfg)
    artists, communities = _scores(network, cfg, partition)
    stats, _ = topology_statistics(network)
    stats.update(
        max_core=max((row["core"] for row in artists), default=0),
        modularity=partition["modularity"],
        communities=partition["communities"],
        native_directed=network.is_directed(),
    )
    values = {
        "snapshot_id": graph["run_id"],
        "policy": policy,
        "projection": "music_credit",
        "artifact": "Neo4j local · " + graph["run_id"] if snapshot == neo4j_primary.NAME
        else "Expanded research projection · in memory",
        "statistics": stats,
        "artists": artists,
        "communities": communities,
    }
    tables = {
        "topology": [stats],
        "centrality": artists,
        "community_distribution": communities,
        "community_trials": trials,
        "community_stability": stability,
    }
    return values, tables, edges_from_preview(graph, policy, "music_credit")


def analysis(policy, snapshot=NAME):
    with ANALYSIS_LOCK:
        return _analysis(policy, snapshot)
