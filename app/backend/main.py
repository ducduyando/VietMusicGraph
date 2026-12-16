"""Versioned VietMusicGraph application API. Serve with uvicorn on loopback."""

from functools import lru_cache
import logging
import os
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import requests

from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA
from vietmusicgraph.core.io import file_lock, read_json
from . import expanded, neo4j_primary

from .final_network import PROJECTIONS, TABLES, FinalArtifactError
from .neo4j_view import AuraReadError, aura_neighborhood
from .portraits import artist_image, release_image
from .router_model import RouterModel
from .views import (
    ROOT,
    CORPUS_PATH,
    DATA_ROOT,
    FINAL_SNA,
    FINAL_TOPIC_ID,
    POLICIES,
    SNAPSHOTS,
    artist_network,
    collaboration_graph,
    csv_artifact,
    final_table,
    projected_view,
    projection_edges,
    revision_from_url,
    load,
    network_overview,
    network_rows,
    public_evidence,
    score_graph,
    snapshot_path,
)

Snapshot = Literal[
    "G0", "G2", "G2_IMPROVED", "G2_TOPIC", "knowledge_graph", "expanded_research", "neo4j_primary"
]


def _default_snapshot() -> Snapshot:
    if neo4j_primary.enabled():
        return neo4j_primary.NAME
    if expanded.enabled():
        return expanded.NAME
    if os.getenv("VMG_APP_G0_SNAPSHOT") and not (snapshot_path("knowledge_graph") / "manifest.json").is_file():
        return "G0"
    return "knowledge_graph"


DEFAULT_SNAPSHOT = _default_snapshot()
Policy = Literal["strict", "working"]
Projection = Literal[
    "music_credit",
    "direct_artists",
    "combined_artists",
    "management",
    "artist_collective_membership",
    "exclusive_songwriting",
    "performance",
    "mentorship",
    "music_credit_pairs_only",
    "music_credit_fractional",
]

Identifier = Annotated[str, Query(min_length=1, max_length=180)]
router = APIRouter()
LOGGER = logging.getLogger(__name__)
INFERENCE_LOCK = Lock()


class GraphNode(BaseModel):
    id: str
    name: str
    type: str
    aliases: list[str] = Field(default_factory=list)
    primary_role: str | None = None
    secondary_roles: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    wikipedia_url: str | None = None
    centrality: float | None = None
    community: int | None = None


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    relation: str
    eligibility: str
    status: str | None = None
    source_rights: str | None = None
    evidence: list[dict] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    weight: float | None = None
    product_ids: list[str] = Field(default_factory=list)
    supporting_edge_ids: list[str] = Field(default_factory=list)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    relations: list[str] = Field(default_factory=list)
    relationship_scope: str | None = None
    rendition_title: str | None = None
    event_type: str | None = None
    event_year: int | str | None = None
    contract_status: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    date_precision: str | None = None
    competition_id: str | None = None
    stage_scope: str | None = None


class GraphSlice(BaseModel):
    snapshot: Snapshot
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    omitted_edges: int = 0
    snapshot_id: str | None = None
    policy: Policy | None = None
    projection: str | None = None
    analytics_projection: Projection | None = None
    data_source: Literal["neo4j", "hybrid", "snapshot", "snapshot_fallback"] | None = None


class GraphPath(GraphSlice):
    found: bool
    hops: int | None


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=350)
    snapshot: Snapshot = DEFAULT_SNAPSHOT
    policy: Policy = "working"
    projection: Projection = "music_credit"
    max_hops: int = Field(default=4, ge=1, le=4)


def _view(snapshot):
    try:
        return load(snapshot)
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        raise HTTPException(503, "Snapshot chưa sẵn sàng hoặc chưa qua kiểm tra toàn vẹn.") from error


def _node(view, id, kind=None):
    result = view.nodes.get(id)
    if not result or (kind and result["type"] != kind):
        raise HTTPException(404, "Không tìm thấy thực thể trong snapshot.")
    return result


def _kind(kind):
    if kind and kind not in NODE_TYPES:
        raise HTTPException(422, "Loại nút không hợp lệ.")
    return kind


def _relation(relation):
    if relation and relation not in SCHEMA:
        raise HTTPException(422, "Loại quan hệ không hợp lệ.")
    return relation


def _community_ids(view, policy, community, projection="music_credit"):
    if community is None:
        return None
    rows, _ = network_rows(view, policy, projection)
    ids = {row["id"] for row in rows.get("artists", []) if str(row.get("community")) == str(community)}
    if not ids:
        raise HTTPException(404, "Không tìm thấy cộng đồng theo chính sách đã chọn.")
    return ids


def _scope(view, policy, projection, values=None):
    return {
        "snapshot": view.name,
        "snapshot_id": view.manifest["id"],
        "policy": policy,
        "projection": projection,
        "analytics_artifact": (values or {}).get("artifact"),
    }


def _traversal_view(view, policy, projection):
    if projection is None:
        return view
    projected = projected_view(view, policy, projection)
    if projected is None:
        raise HTTPException(503, "Phép chiếu chưa có kết quả khớp snapshot.")
    return projected


def _graph_response(view, policy, graph, projection, metrics_projection="music_credit"):
    metric = projection or metrics_projection
    return {
        **score_graph(view, policy, graph, metric),
        "projection": projection or "knowledge_graph",
        "analytics_projection": metric,
    }


def _edge_lookup(view, identifier, policy):
    return next(
        (edge for edge in view.edges if edge["id"] == identifier and edge["eligibility"] in POLICIES[policy]),
        None,
    )


@router.get("/graph/nodes/{id}")
def node_details(
    id: str,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    view = _view(snapshot)
    node = _node(view, id)
    values, _ = network_rows(view, policy, projection)
    eligible = [edge for edge in view.incident[id] if edge["eligibility"] in POLICIES[policy]]
    urls = dict.fromkeys([*node["sources"], node["wikipedia_url"]])
    return {
        **_scope(view, policy, projection, values),
        "node": node,
        "source_links": [
            {"source_url": url, "source_revision": revision_from_url(url), "validation_status": None}
            for url in urls
            if url
        ],
        "incident_edge_count": len(eligible),
        "incident_evidence": [
            {"edge_id": e["id"], "relation": e["relation"], "evidence": e["evidence"]}
            for e in eligible[:limit]
        ],
        "metrics": next((r for r in values.get("artists", []) if r["id"] == id), None),
    }


@router.get("/graph/edges/{id}")
def edge_details(
    id: str,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection | None = None,
):
    view = _view(snapshot)
    scope = _traversal_view(view, policy, projection)
    edge = (
        next((edge for edge in scope.edges if edge["id"] == id), None)
        if projection
        else _edge_lookup(view, id, policy)
    )
    if edge is None:
        raise HTTPException(404, "Không tìm thấy cạnh theo phạm vi đã chọn.")
    values, _ = network_rows(view, policy, projection or "music_credit")
    by_id = {row["id"]: row for row in view.edges if row["eligibility"] in POLICIES[policy]}
    proofs = [by_id[key] for key in edge.get("supporting_edge_ids", []) if key in by_id]
    return {
        **_scope(view, policy, projection or "knowledge_graph", values),
        "edge": edge,
        "endpoints": [view.nodes[edge["source"]], view.nodes[edge["target"]]],
        "supporting_edges": proofs,
    }


@router.get("/analytics/projections")
def projections(snapshot: Snapshot = DEFAULT_SNAPSHOT, policy: Policy = "working"):
    view = _view(snapshot)
    output = []
    for projection in PROJECTIONS:
        rows = final_table(view, policy, projection, "topology")
        if rows:
            output.append(
                {
                    "id": projection,
                    "nodes": rows[0]["nodes"],
                    "edges": rows[0]["edges"],
                    "native_directed": rows[0]["native_directed"],
                }
            )
    return {
        "snapshot": snapshot,
        "snapshot_id": view.manifest["id"],
        "policy": policy,
        "default_projection": "music_credit",
        "projections": output,
    }


@router.get("/analytics/tables/{name}")
def analytics_table(
    name: str,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    if name not in TABLES:
        raise HTTPException(404, "Bảng phân tích không hợp lệ.")
    view = _view(snapshot)
    rows = final_table(view, policy, projection, name)
    if rows is None:
        raise HTTPException(503, "Chưa có bảng phân tích khớp snapshot.")
    return {
        **_scope(view, policy, projection, {"artifact": "final-knowledge-graph-sna/run_manifest.json"}),
        "table": name,
        "total": len(rows),
        "offset": offset,
        "rows": rows[offset : offset + limit],
    }


@router.get("/health")
def health():
    statuses = {}
    for name in SNAPSHOTS:
        if name in {expanded.NAME, neo4j_primary.NAME}:
            # Loading the candidate is deferred until a research request.
            statuses[name] = None
            continue
        try:
            statuses[name] = load(name).manifest["id"]
        except (OSError, ValueError, KeyError):
            statuses[name] = None
    return {
        "status": "ok" if statuses["G0"] and statuses["knowledge_graph"] else "degraded",
        "read_only": True,
        "snapshots": statuses,
        "official_snapshot_id": FINAL_TOPIC_ID,
        "official_snapshot": "knowledge_graph",
        "official_label": "Knowledge Graph",
        "default_projection": "music_credit",
        "default_policy": "working",
        "expanded_research_enabled": expanded.enabled(),
        "neo4j_primary_enabled": neo4j_primary.enabled(),
    }


@router.get("/graph/defaults")
def graph_defaults():
    return {
        "snapshot": DEFAULT_SNAPSHOT,
        "official_available": (snapshot_path("knowledge_graph") / "manifest.json").is_file(),
        "g0_label": "Atlas V2" if snapshot_path("G0").name.startswith("vmg-v2-") else "Mạng cơ sở",
        "expanded_research_enabled": expanded.enabled(),
        "neo4j_primary_enabled": neo4j_primary.enabled(),
    }


@router.get("/graph/snapshots")
def snapshots():
    output = []
    for name in SNAPSHOTS:
        try:
            view = load(name)
            output.append(
                {
                    "name": name,
                    "available": True,
                    "id": view.manifest["id"],
                    "rights": view.manifest.get("source_rights_status"),
                    "label": (
                        "Knowledge Graph"
                        if view.manifest["id"] == FINAL_TOPIC_ID
                        else "Expanded research graph"
                        if name == expanded.NAME
                        else "Local Neo4j"
                        if name == neo4j_primary.NAME
                        else "Historical reference"
                    ),
                    "official": view.manifest["id"] == FINAL_TOPIC_ID,
                }
            )
        except (OSError, ValueError, KeyError, RuntimeError):
            output.append({"name": name, "available": False, "id": None, "rights": None})
    return output


@router.get("/analytics/atlas-experiment")
def atlas_experiment():
    metrics = ROOT / "reports/integration/atlas_credit_correction"
    consolidated = ROOT / "reports/consolidation"
    try:
        comparison = read_json(metrics / "frontend_summary.json")
        experiment = read_json(metrics / "experiment_manifest.json")
        expanded = read_json(consolidated / "expanded_manifest.json")
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Chưa có kết quả Atlas khớp snapshot.") from exc
    if expanded.get("candidate_sha256") != experiment["qa_identity"]["candidate_sha256"]:
        raise HTTPException(503, "Kết quả Atlas thuộc các snapshot khác nhau.")
    baseline_digest = experiment["sna_identity"]["snapshots"]["G0"]["sha256"]
    if _view("knowledge_graph").manifest["checksums"].get("preview.json") != baseline_digest:
        raise HTTPException(503, "Knowledge Graph hiện tại không khớp mốc đối chiếu Atlas.")
    strict, extra = (expanded["edge_eligibility"][k] for k in ("strict", "working_only"))
    return {
        **comparison,
        "scope": "research_aggregates",
        "label": "Đồ thị mở rộng",
        "policy": "working",
        "projection": "music_credit",
        "nodes": sum(expanded["nodes_by_type"].values()),
        "working_edges": strict + extra,
        "strict_edges": strict,
        "relation_types": len(expanded["edges_by_predicate"]),
        "discovery_assertions": expanded["discovery_assertions"],
    }


@router.get("/graph/statistics")
def statistics(snapshot: Snapshot = DEFAULT_SNAPSHOT, policy: Policy = "working"):
    return _view(snapshot).statistics(policy)


@router.get("/graph/schema")
def schema():
    return {"node_types": list(NODE_TYPES), "relations": sorted(SCHEMA), "relation_endpoints": SCHEMA}


@router.get("/graph/search", response_model=list[GraphNode])
def search(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    q: Annotated[str, Query(max_length=130)] = "",
    kind: Annotated[str | None, Query(max_length=32)] = None,
    community: Annotated[int | None, Query(ge=0)] = None,
    projection: Projection = "music_credit",
    limit: Annotated[int, Query(ge=1, le=35)] = 12,
):
    view = _view(snapshot)
    return view.search(q.strip(), _kind(kind), limit, _community_ids(view, policy, community, projection))


@router.get("/graph/neighborhood", response_model=GraphSlice)
def neighborhood(
    id: Identifier,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    hops: Annotated[int, Query(ge=1, le=3)] = 1,
    limit: Annotated[int, Query(ge=1, le=90)] = 36,
    relation: Annotated[str | None, Query(max_length=64)] = None,
    kind: Annotated[str | None, Query(max_length=32)] = None,
    community: Annotated[int | None, Query(ge=0)] = None,
    projection: Projection | None = None,
):
    view = _view(snapshot)
    _node(view, id)
    scope = _traversal_view(view, policy, projection)
    metric = projection or "music_credit"
    relation = _relation(relation)
    kind = _kind(kind)
    community_ids = _community_ids(view, policy, community, metric)
    source = "neo4j" if view.name == neo4j_primary.NAME else "snapshot"
    if (
        projection is None
        and hops == 1
        and os.getenv("VMG_APP_NEO4J_ENV_FILE")
        and view.manifest["id"] == os.getenv("VMG_APP_NEO4J_RUN_ID")
    ):
        try:
            graph = aura_neighborhood(view, id, policy, limit, relation, kind, community_ids)
        except (AuraReadError, ImportError, KeyError, OSError, ValueError) as exc:
            LOGGER.warning("Neo4j neighborhood unavailable (%s)", type(exc).__name__)
            source = "snapshot_fallback"
        else:
            return _graph_response(view, policy, graph, projection)
    graph = scope.neighborhood(id, policy, hops, limit, relation, kind, community_ids)
    return _graph_response(view, policy, {**graph, "data_source": source}, projection)


@router.get("/graph/path", response_model=GraphPath)
def path(
    source: Identifier,
    target: Identifier,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    max_hops: Annotated[int, Query(ge=1, le=6)] = 5,
    relation: Annotated[str | None, Query(max_length=64)] = None,
    projection: Projection | None = None,
):
    view = _view(snapshot)
    _node(view, source)
    _node(view, target)
    if view.name == neo4j_primary.NAME and projection is None:
        try:
            live = neo4j_primary.path(view, source, target, policy, max_hops, _relation(relation))
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            raise HTTPException(503, "Neo4j không trả được đường đi đã kiểm chứng.") from error
        return _graph_response(view, policy, {**live, "data_source": "neo4j"}, None)
    scope = _traversal_view(view, policy, projection)
    return _graph_response(
        view, policy, scope.path(source, target, policy, max_hops, _relation(relation)), projection
    )


@router.get("/artists", response_model=list[GraphNode])
def artists(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    q: Annotated[str, Query(max_length=130)] = "",
    limit: Annotated[int, Query(ge=1, le=35)] = 12,
):
    return _view(snapshot).search(q.strip(), "Artist", limit)


@router.get("/explore/network")
def explore_network(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    return network_overview(_view(snapshot), policy, projection)


@router.get("/competitions")
def competitions(snapshot: Snapshot = DEFAULT_SNAPSHOT, policy: Policy = "working"):
    view = _view(snapshot)
    seasons = []
    for identifier, node in view.nodes.items():
        if node["type"] != "Competition":
            continue
        artists = {
            edge["source"] for edge in view.incident[identifier]
            if edge["relation"] == "CONTESTANT_IN" and edge["eligibility"] in POLICIES[policy]
        }
        seasons.append({"id": identifier, "name": node["name"], "count": len(artists)})
    return sorted(seasons, key=lambda row: row["name"])


@router.get("/competitions/{id}/contestants")
def contestants(id: str, snapshot: Snapshot = DEFAULT_SNAPSHOT, policy: Policy = "working"):
    view = _view(snapshot)
    _node(view, id, "Competition")
    artists = {
        edge["source"] for edge in view.incident[id]
        if edge["relation"] == "CONTESTANT_IN" and edge["eligibility"] in POLICIES[policy]
    }
    return sorted(({"id": key, "name": view.nodes[key]["name"]} for key in artists),
                  key=lambda row: row["name"])


@router.get("/artists/{id}")
def artist(
    id: str,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    _node(view, id, "Artist")
    values, _ = network_rows(view, policy, projection)
    return {**view.artist(id, policy), **_scope(view, policy, projection, values)}


@router.get("/artists/{id}/portrait")
def portrait(id: str, snapshot: Snapshot = DEFAULT_SNAPSHOT):
    if snapshot in {expanded.NAME, neo4j_primary.NAME}:
        raise HTTPException(404, "Ảnh catalog không có trong chế độ nghiên cứu.")
    node = _node(_view(snapshot), id, "Artist")
    prefix, _, artist_id = id.rpartition(":")
    url = artist_image(artist_id if prefix == "itunes:artist" else node.get("itunes_artist_id", ""))
    if not url:
        raise HTTPException(404, "Chưa có ảnh nghệ sĩ từ nguồn đã liên kết.")
    return RedirectResponse(url)


@router.get("/graph/nodes/{id}/artwork")
def artwork(id: str, snapshot: Snapshot = DEFAULT_SNAPSHOT):
    if snapshot in {expanded.NAME, neo4j_primary.NAME}:
        raise HTTPException(404, "Ảnh catalog không có trong chế độ nghiên cứu.")
    url = release_image(_node(_view(snapshot), id))
    if not url:
        raise HTTPException(404, "Chưa có ảnh bìa từ nguồn đã liên kết.")
    return RedirectResponse(url)


@router.get("/analytics/career-layers")
def career_layers(
    snapshot: Snapshot = DEFAULT_SNAPSHOT, policy: Policy = "working", artist: str | None = None
):
    view = _view(snapshot)
    if artist:
        _node(view, artist, "Artist")
    layers, matches = {}, []
    for alias, projection in {
        "exclusive_songwriting": "exclusive_songwriting",
        "performance": "performance",
        "management": "management",
        "mentorship": "mentorship",
        "combined": "direct_artists",
        "artist_collective_membership": "artist_collective_membership",
    }.items():
        values, _ = network_rows(view, policy, projection)
        if values:
            layers[alias] = {
                "statistics": values["statistics"],
                "projection": projection,
                "artifact": values.get("artifact"),
            }
            if artist:
                matches.extend(
                    {**row, "entity_id": artist, "layer": alias}
                    for row in values["artists"]
                    if row["id"] == artist
                )
    if layers:
        return {
            "available": True,
            "layers": layers,
            "artist_metrics": matches,
            "snapshot_id": view.manifest["id"],
            "policy": policy,
        }
    return {
        "available": False,
        "layers": {},
        "artist_metrics": [],
        "snapshot_id": view.manifest["id"],
        "policy": policy,
    }


@router.get("/artists/{id}/metrics")
def metrics(
    id: str,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    _node(view, id, "Artist")
    values, _ = network_rows(view, policy, projection)
    return {
        **_scope(view, policy, projection, values),
        "available": bool(values),
        "metrics": next((row for row in values.get("artists", []) if row["id"] == id), None),
    }


@router.get("/artists/{id}/network")
def network(
    id: str,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    _node(view, id, "Artist")
    result = artist_network(view, id, policy, projection)
    values, _ = network_rows(view, policy, projection)
    return {**_scope(view, policy, projection, values), "available": result is not None, **(result or {})}


@router.get("/analytics/overview")
def overview(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    values, path = network_rows(view, policy, projection)
    ranked = values.get("artists", [])[:12]
    preview = artist_network(view, ranked[0]["id"], policy, projection) if ranked else None
    return {
        **_scope(view, policy, projection, values),
        "graph": view.statistics(policy),
        "available": bool(values),
        "network": values.get("statistics"),
        "rankings": ranked,
        "communities": values.get("communities", []),
        "preview": preview["graph"] if preview else None,
        "small_world": _small_world(view, path, policy, projection) if values else [],
    }


@router.get("/analytics/rankings")
def rankings(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    metric: Literal["pagerank", "degree", "betweenness", "closeness", "core", "weighted_degree"] = "pagerank",
    projection: Projection = "music_credit",
    limit: Annotated[int, Query(ge=1, le=40)] = 20,
    min_core: Annotated[int, Query(ge=0)] = 0,
):
    view = _view(snapshot)
    values, _ = network_rows(view, policy, projection)
    eligible = (row for row in values.get("artists", []) if (row.get("core") or 0) >= min_core)
    ranked = sorted(eligible, key=lambda row: (-float(row.get(metric) or 0), row["id"]))
    return {
        **_scope(view, policy, projection, values),
        "available": bool(values),
        "metric": metric,
        "artists": ranked[:limit],
    }


@router.get("/analytics/communities")
def communities(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    values, _ = network_rows(view, policy, projection)
    return {
        **_scope(view, policy, projection, values),
        "available": bool(values),
        "statistics": values.get("statistics"),
        "communities": values.get("communities", []),
    }


@router.get("/analytics/communities/{id}")
def community(
    id: int,
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    ids = _community_ids(view, policy, id, projection)
    values, result_path = network_rows(view, policy, projection)
    scores = {row["id"]: row for row in values.get("artists", [])}
    summary = next((c for c in values.get("communities", []) if str(c["community"]) == str(id)), {})
    members = [row for row in values.get("artists", []) if row["id"] in ids]
    display = {row["id"] for row in members[:36]}
    edges = projection_edges(view, policy, projection)
    if edges is None:
        from .views import _legacy_projection

        graph_data = _legacy_projection(result_path, policy)
        edges = (
            graph_data["edges"] if graph_data and graph_data.get("snapshot_id") == view.manifest["id"] else []
        )
    graph = collaboration_graph(view, display, edges, scores)
    return {
        **_scope(view, policy, projection, values),
        "community": summary,
        "members": members,
        "graph": score_graph(view, policy, graph, projection),
        "bridges": sorted(
            (row for row in members if row.get("external_degree")),
            key=lambda row: (-row["betweenness"], row["id"]),
        )[:10],
    }


def _small_world(view, path, policy, projection):
    if view.name in {expanded.NAME, neo4j_primary.NAME}:
        return []
    final = final_table(view, policy, projection, "small_world")
    if final is not None:
        return [{key: "" if value is None else str(value) for key, value in row.items()} for row in final]
    return [row for row in csv_artifact(path, "small_world_comparison.csv") if row.get("policy") == policy]


@router.get("/analytics/small-world")
def small_world(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    values, path = network_rows(view, policy, projection)
    rows = _small_world(view, path, policy, projection) if values else []
    return {**_scope(view, policy, projection, values), "available": bool(rows), "comparison": rows}


@router.get("/analytics/core")
def core(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    values, _ = network_rows(view, policy, projection)
    ranked = [row for row in values.get("artists", []) if row.get("core") is not None]
    maximum = max((row["core"] for row in ranked), default=None)
    return {
        **_scope(view, policy, projection, values),
        "available": bool(values),
        "maximum": maximum,
        "artists": [row for row in ranked if row["core"] == maximum],
    }


@router.get("/chat/examples")
def examples(
    snapshot: Snapshot = DEFAULT_SNAPSHOT,
    policy: Policy = "working",
    projection: Projection = "music_credit",
):
    view = _view(snapshot)
    values, _ = network_rows(view, policy, projection)
    output = []
    for item in values.get("artists", [])[:10]:
        result = artist_network(view, item["id"], policy, projection)
        if result and result["partners"]:
            first, second = item["name"], result["partners"][0]["partner"]["name"]
            output.extend(
                [
                    f"{first} và {second} có bài hát chung nào?",
                    f"Đường đi từ {first} đến {second} là gì?",
                    f"{first} thuộc cộng đồng nào?",
                    f'So sánh PageRank của "{first}" và "{second}".',
                ]
            )
            break
    if pair := view.shared_producer_pair(policy):
        first, second = pair
        output.append(f'"{first}" và "{second}" có nhà sản xuất chung nào?')
    if values:
        output.extend(["Ai thuộc lõi mạng cộng tác?", "Ai có PageRank cao nhất?"])
    return output


def _qa_path(item):
    if isinstance(item, dict):
        return item.get("nodes") or item.get("entity_ids") or item.get("node_ids") or []
    return item if isinstance(item, list) else []


@lru_cache(maxsize=4)
def _qa_engine(name, snapshot, corpus, analytics_file, policy, projection, _artifact_stamps):
    from vietmusicgraph.graphrag.service import GraphQA
    from vietmusicgraph.graphrag.text_index import DenseTextIndex, E5Embedder, TextIndex

    if name in {expanded.NAME, neo4j_primary.NAME}:
        from vietmusicgraph.graphrag.repository import LocalGraphRepository

        engine = GraphQA(
            LocalGraphRepository(
                neo4j_primary.preview() if name == neo4j_primary.NAME else expanded.preview(),
                eligibility=policy,
                validate=False,
            ),
            TextIndex.from_path(corpus) if corpus else None,
        )
    else:
        engine = GraphQA.from_paths(snapshot, corpus, analytics_file, eligibility=policy)
    values, _ = network_rows(load(name), policy, projection)
    if values:
        engine.analytics = values
        engine.analytics_path = values.get("artifact") or "artist_metrics.json"
    directory = DATA_ROOT / "data/cache/embeddings"
    model = directory / "multilingual-e5-small"
    if engine.text_index is not None and model.is_dir():
        try:
            engine.dense = DenseTextIndex(engine.text_index, E5Embedder(model), directory / "vietmusicgraph")
        except (ImportError, OSError, RuntimeError, ValueError):
            LOGGER.exception("Dense retrieval could not be initialized; using lexical retrieval")
    return engine


@lru_cache(maxsize=2)
def _qa_model(tag, memory_only=False):
    import yaml

    from vietmusicgraph.evaluation.extraction_benchmark import inference_settings

    config = yaml.safe_load((ROOT / "configs/corpus_model.yaml").read_text(encoding="utf-8"))
    if tag == "auto":
        tag = config["primary_model"]
    if tag != config["primary_model"]:
        raise ValueError("Only the pinned Qwen2.5-3B research model is enabled")
    config.update(context_tokens=4096, timeout_seconds=90)
    model = inference_settings(ROOT, tag, DATA_ROOT / "data/cache/model_responses", config)
    if memory_only:
        model.cache = None
    if model.metadata["revision"] != config["primary_revision"]:
        raise ValueError("Configured primary Ollama revision differs from research configuration")
    return model


@router.post("/chat/query")
def chat(body: ChatRequest):
    view = _view(body.snapshot)
    if len(body.question.strip()) < 3:
        raise HTTPException(422, "Câu hỏi cần ít nhất ba ký tự.")
    metrics, result_path = network_rows(view, body.policy, body.projection)
    research = body.snapshot in {expanded.NAME, neo4j_primary.NAME}
    snapshot = None if research else snapshot_path(body.snapshot)
    licensed_neo4j = body.snapshot == neo4j_primary.NAME and not neo4j_primary.preview()["complete"]
    router_configured = bool(os.getenv("VMG_APP_9ROUTER_MODEL", "").strip()) and (
        licensed_neo4j or (not research and not neo4j_primary.enabled())
    )
    corpus = None if licensed_neo4j and router_configured else CORPUS_PATH
    analytics = None if research else result_path / "artist_metrics.json"
    tracked_files = (
        snapshot / "manifest.json" if snapshot else None,
        corpus / "manifest.json" if corpus else None,
        analytics,
        FINAL_SNA / "run_manifest.json",
        FINAL_SNA / "centrality.csv",
    )
    try:
        stamps = tuple(path.stat().st_mtime_ns if path and path.is_file() else None for path in tracked_files)
        synthetic = view.manifest.get("source_rights_status", "").startswith("Synthetic")
        engine = _qa_engine(
            body.snapshot,
            snapshot,
            corpus if stamps[1] and not synthetic else None,
            analytics if stamps[2] else None,
            body.policy,
            body.projection,
            stamps,
        )
        from vietmusicgraph.graphrag.model_reasoning import production_answer

        tag = os.getenv("VMG_APP_MODEL")
        question = body.question.strip()
        result = None
        fallback_reason = "model_disabled" if not tag else "model_busy"
        if router_configured:
            try:
                router_model = RouterModel.from_environment(loopback_only=licensed_neo4j)
                routed = production_answer(engine, router_model, question, max_hops=body.max_hops)
                if routed["execution_mode"] == "slm_verified_verbalization":
                    result = routed
                    result["llm_provider"] = "9Router"
                    result["router_model"] = routed.get("model")
                    result["router_requested_model"] = router_model.model
                else:
                    fallback_reason = routed.get("generation_status") or routed["execution_mode"]
            except (OSError, ValueError, TypeError, requests.RequestException) as error:
                fallback_reason = type(error).__name__
                LOGGER.info("9Router unavailable. Trying the configured fallback")
        if result is None and tag and INFERENCE_LOCK.acquire(blocking=False):
            try:
                with file_lock(DATA_ROOT / "data/cache/ollama-inference.lock", timeout=0):
                    result = production_answer(
                        engine, _qa_model(tag, research), question, max_hops=body.max_hops
                    )
                    if router_configured:
                        result["fallback_reason"] = fallback_reason
            except (OSError, ValueError, KeyError, TimeoutError, requests.RequestException) as error:
                fallback_reason = type(error).__name__
                LOGGER.info("Using deterministic QA while the local model is busy or unavailable")
            finally:
                INFERENCE_LOCK.release()
        if result is None:
            result = production_answer(engine, None, question, max_hops=body.max_hops)
            result["fallback_reason"] = fallback_reason
    except (ImportError, OSError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(503, "Không thể truy xuất đủ dữ liệu từ bộ chỉ mục cục bộ.") from error
    for item in result.get("sources", []):
        if item.get("type") == "analytics" and item.get("artifact"):
            item["artifact"] = metrics.get("artifact") or "artist_metrics.json"
            item["projection"] = body.projection
            item["policy"] = body.policy
            item["snapshot_id"] = view.manifest["id"]
    ids = {identifier for identifier in result.get("answer_entities", []) if identifier in view.nodes}
    edge_ids = set()
    for item in result.get("paths", []):
        for node in _qa_path(item):
            if isinstance(node, str) and node in view.nodes:
                ids.add(node)
        if isinstance(item, dict):
            for key in ("edge_ids", "relationship_ids"):
                edge_ids.update(value for value in item.get(key, []) if isinstance(value, str))
    for item in result.get("facts", []):
        if not isinstance(item, dict):
            continue
        item["evidence"] = public_evidence(item["evidence"])
        for key in ("source", "target", "source_id", "target_id"):
            value = item.get(key)
            if isinstance(value, str) and value in view.nodes:
                ids.add(value)
        for key in ("id", "edge_id", "relationship_id"):
            value = item.get(key)
            if isinstance(value, str):
                edge_ids.add(value)
    edges = [edge for edge in view.edges if edge["id"] in edge_ids]
    evidence = {item["id"]: item for edge in edges for item in edge["evidence"]}
    for citation in result.get("sources", []):
        binding = evidence.get(citation.get("evidence_id"))
        if binding:
            citation["source_revision"] = binding["source_revision"]
        elif citation.get("type") != "analytics":
            citation["source_revision"] = revision_from_url(citation.get("source_url") or citation.get("url"))
    ids.update(edge[key] for edge in edges for key in ("source", "target"))
    return {
        **result,
        **_scope(view, body.policy, body.projection, metrics),
        "pipeline": "M6",
        "reasoning_scope": body.snapshot if research else "knowledge_graph",
        "mode": result["execution_mode"],
        "text_retrieval": "lexical_and_dense" if engine.dense else "lexical" if engine.text_index else None,
        "graph": _graph_response(
            view, body.policy, view.graph_for(sorted(ids), edges), None, body.projection
        ),
    }


app = FastAPI(title="VietMusicGraph", version="1.0")


@app.exception_handler(FinalArtifactError)
def mismatched_analytics(request, error):
    LOGGER.warning("Final SNA artifact mismatch: %s", error)
    return JSONResponse(
        status_code=503, content={"detail": "Bảng phân tích không khớp dữ liệu đã đóng băng."}
    )


app.include_router(router, prefix="/api/v1")
app.include_router(router, prefix="/api", include_in_schema=False)
frontend = ROOT / "app" / "frontend" / "dist"
if (frontend / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")


@app.middleware("http")
async def local_requests(request: Request, call_next):
    # A browser on a different origin cannot submit queries to a private graph.
    origin = request.headers.get("origin")
    expected = {str(request.base_url).rstrip("/"), "http://127.0.0.1:5173", "http://localhost:5173"}
    if (expanded.enabled() or neo4j_primary.enabled()) and (
        not request.client
        or request.client.host not in expanded.LOOPBACK
        or not expanded.local_authority(str(request.base_url))
        or (origin and not expanded.local_authority(origin))
    ):
        return JSONResponse({"detail": "Chế độ nghiên cứu chỉ mở trên máy cục bộ."}, status_code=403)
    if origin and origin not in expected:
        return JSONResponse({"detail": "Nguồn yêu cầu không được phép."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/", include_in_schema=False)
def shell():
    index = frontend / "index.html"
    if not index.is_file():
        raise HTTPException(503, "Chưa có bản build giao diện. Chạy npm --prefix app/frontend run build.")
    return FileResponse(index)


@app.get("/bao-cao-v2", include_in_schema=False)
def expansion_report():
    report = ROOT / "results" / "VietMusicGraph-V2.html"
    if not report.is_file():
        report = ROOT / "docs" / "VietMusicGraph-V2.html"
    if not report.is_file():
        raise HTTPException(404, "Chưa tạo báo cáo V2.")
    return FileResponse(report, media_type="text/html")
