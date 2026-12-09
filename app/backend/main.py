"""Versioned VietMusicGraph application API. Serve with uvicorn on loopback."""

from functools import lru_cache
import logging
import os
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import requests

from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA
from vietmusicgraph.core.io import file_lock

from .views import (
    ROOT,
    CORPUS_PATH,
    SNAPSHOTS,
    TOPIC_RUN,
    artist_network,
    collaboration_graph,
    csv_artifact,
    load,
    network_rows,
    public_evidence,
    score_graph,
    snapshot_path,
)

Snapshot = Literal["G0", "G2", "G2_IMPROVED", "G2_TOPIC"]
Policy = Literal["strict", "working"]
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


class GraphSlice(BaseModel):
    snapshot: Snapshot
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    omitted_edges: int = 0


class GraphPath(GraphSlice):
    found: bool
    hops: int | None


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=350)
    snapshot: Snapshot = "G0"
    policy: Policy = "working"
    max_hops: int = Field(default=4, ge=1, le=4)


def _view(snapshot):
    try:
        return load(snapshot)
    except (OSError, ValueError, KeyError) as error:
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


def _community_ids(view, policy, community):
    if community is None:
        return None
    rows, _ = network_rows(view, policy)
    ids = {row["id"] for row in rows.get("artists", []) if str(row.get("community")) == str(community)}
    if not ids:
        raise HTTPException(404, "Không tìm thấy cộng đồng theo chính sách đã chọn.")
    return ids


@router.get("/health")
def health():
    statuses = {}
    for name in SNAPSHOTS:
        try:
            statuses[name] = load(name).manifest["id"]
        except (OSError, ValueError, KeyError):
            statuses[name] = None
    return {"status": "ok" if statuses["G0"] else "degraded", "read_only": True, "snapshots": statuses}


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
                }
            )
        except (OSError, ValueError, KeyError):
            output.append({"name": name, "available": False, "id": None, "rights": None})
    return output


@router.get("/graph/statistics")
def statistics(snapshot: Snapshot = "G0", policy: Policy = "working"):
    return _view(snapshot).statistics(policy)


@router.get("/graph/schema")
def schema():
    return {"node_types": list(NODE_TYPES), "relations": sorted(SCHEMA)}


@router.get("/graph/search", response_model=list[GraphNode])
def search(
    snapshot: Snapshot = "G0",
    policy: Policy = "working",
    q: Annotated[str, Query(max_length=130)] = "",
    kind: Annotated[str | None, Query(max_length=32)] = None,
    community: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=35)] = 12,
):
    view = _view(snapshot)
    return view.search(q.strip(), _kind(kind), limit, _community_ids(view, policy, community))


@router.get("/graph/neighborhood", response_model=GraphSlice)
def neighborhood(
    id: Identifier,
    snapshot: Snapshot = "G0",
    policy: Policy = "working",
    hops: Annotated[int, Query(ge=1, le=3)] = 1,
    limit: Annotated[int, Query(ge=1, le=90)] = 36,
    relation: Annotated[str | None, Query(max_length=64)] = None,
    kind: Annotated[str | None, Query(max_length=32)] = None,
    community: Annotated[int | None, Query(ge=0)] = None,
):
    view = _view(snapshot)
    _node(view, id)
    graph = view.neighborhood(
        id, policy, hops, limit, _relation(relation), _kind(kind), _community_ids(view, policy, community)
    )
    return score_graph(view, policy, graph)


@router.get("/graph/path", response_model=GraphPath)
def path(
    source: Identifier,
    target: Identifier,
    snapshot: Snapshot = "G0",
    policy: Policy = "working",
    max_hops: Annotated[int, Query(ge=1, le=6)] = 5,
    relation: Annotated[str | None, Query(max_length=64)] = None,
):
    view = _view(snapshot)
    _node(view, source)
    _node(view, target)
    return score_graph(view, policy, view.path(source, target, policy, max_hops, _relation(relation)))


@router.get("/artists", response_model=list[GraphNode])
def artists(
    snapshot: Snapshot = "G0",
    q: Annotated[str, Query(max_length=130)] = "",
    limit: Annotated[int, Query(ge=1, le=35)] = 12,
):
    return _view(snapshot).search(q.strip(), "Artist", limit)


@router.get("/artists/{id}")
def artist(id: str, snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    _node(view, id, "Artist")
    return view.artist(id, policy)


@router.get("/analytics/career-layers")
def career_layers(snapshot: Snapshot = "G2_TOPIC", policy: Policy = "working", artist: str | None = None):
    from vietmusicgraph.core.io import read_csv, read_json

    view = _view(snapshot)
    summary = TOPIC_RUN / "analysis/layer_summary.json"
    if snapshot != "G2_TOPIC" or not summary.is_file():
        return {"available": False, "layers": {}, "artist_metrics": []}
    data = read_json(summary)
    if data["snapshot"] != view.manifest["id"]:
        return {"available": False, "layers": {}, "artist_metrics": []}
    matches = []
    if artist:
        _node(view, artist, "Artist")
        matches = [
            row
            for row in read_csv(summary.with_name("layer_node_metrics.csv"))
            if row["policy"] == policy and row["entity_id"] == artist
        ]
    return {"available": True, "layers": data["policies"][policy], "artist_metrics": matches}


@router.get("/artists/{id}/metrics")
def metrics(id: str, snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    _node(view, id, "Artist")
    values, _ = network_rows(view, policy)
    return {
        "available": bool(values),
        "metrics": next((row for row in values.get("artists", []) if row["id"] == id), None),
    }


@router.get("/artists/{id}/network")
def network(id: str, snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    _node(view, id, "Artist")
    result = artist_network(view, id, policy)
    return {"available": result is not None, **(result or {})}


@router.get("/analytics/overview")
def overview(snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    values, path = network_rows(view, policy)
    ranked = values.get("artists", [])[:12]
    preview = artist_network(view, ranked[0]["id"], policy) if ranked else None
    return {
        "graph": view.statistics(policy),
        "available": bool(values),
        "network": values.get("statistics"),
        "rankings": ranked,
        "communities": values.get("communities", []),
        "preview": preview["graph"] if preview else None,
        "small_world": _small_world(path, policy) if values else [],
    }


@router.get("/analytics/rankings")
def rankings(
    snapshot: Snapshot = "G0",
    policy: Policy = "working",
    metric: Literal["pagerank", "degree", "betweenness", "core", "weighted_degree"] = "pagerank",
    limit: Annotated[int, Query(ge=1, le=40)] = 20,
):
    view = _view(snapshot)
    values, _ = network_rows(view, policy)
    ranked = sorted(values.get("artists", []), key=lambda row: (-float(row.get(metric) or 0), row["id"]))
    return {"available": bool(values), "metric": metric, "artists": ranked[:limit]}


@router.get("/analytics/communities")
def communities(snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    values, _ = network_rows(view, policy)
    return {
        "available": bool(values),
        "statistics": values.get("statistics"),
        "communities": values.get("communities", []),
    }


@router.get("/analytics/communities/{id}")
def community(id: int, snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    ids = _community_ids(view, policy, id)
    values, result_path = network_rows(view, policy)
    scores = {row["id"]: row for row in values.get("artists", [])}
    summary = next((c for c in values.get("communities", []) if str(c["community"]) == str(id)), {})
    members = [row for row in values.get("artists", []) if row["id"] in ids]
    display = {row["id"] for row in members[:36]}
    edges = csv_artifact(result_path / "networks", f"{policy}_edges.csv")
    # Network projections are JSON and IDs remain stable across policies.
    from .views import _json_at

    candidate = result_path / "networks" / f"{policy}.json"
    try:
        raw = _json_at(candidate, candidate.stat().st_mtime_ns)
        if raw.get("snapshot_id") == view.manifest["id"]:
            edges = raw["edges"]
    except (OSError, ValueError, KeyError):
        pass
    graph = collaboration_graph(view, display, edges, scores)
    return {
        "community": summary,
        "members": members,
        "graph": graph,
        "bridges": [row for row in members if row.get("external_degree")][:10],
    }


def _small_world(path, policy):
    return [row for row in csv_artifact(path, "small_world_comparison.csv") if row.get("policy") == policy]


@router.get("/analytics/small-world")
def small_world(snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    values, path = network_rows(view, policy)
    rows = _small_world(path, policy) if values else []
    return {"available": bool(rows), "comparison": rows}


@router.get("/analytics/core")
def core(snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    values, _ = network_rows(view, policy)
    ranked = [row for row in values.get("artists", []) if row.get("core") is not None]
    maximum = max((row["core"] for row in ranked), default=None)
    return {
        "available": bool(values),
        "maximum": maximum,
        "artists": [row for row in ranked if row["core"] == maximum],
    }


@router.get("/chat/examples")
def examples(snapshot: Snapshot = "G0", policy: Policy = "working"):
    view = _view(snapshot)
    values, _ = network_rows(view, policy)
    output = []
    for item in values.get("artists", [])[:10]:
        result = artist_network(view, item["id"], policy)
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
def _qa_engine(snapshot, corpus, analytics, policy, _artifact_stamps):
    from vietmusicgraph.graphrag.service import GraphQA
    from vietmusicgraph.graphrag.text_index import DenseTextIndex, E5Embedder

    engine = GraphQA.from_paths(snapshot, corpus, analytics, eligibility=policy)
    directory = ROOT / "data/cache/embeddings"
    model = directory / "multilingual-e5-small"
    if engine.text_index is not None and model.is_dir():
        try:
            engine.dense = DenseTextIndex(engine.text_index, E5Embedder(model), directory / "vietmusicgraph")
        except (ImportError, OSError, RuntimeError, ValueError):
            LOGGER.exception("Dense retrieval could not be initialized; using lexical retrieval")
    return engine


@lru_cache(maxsize=2)
def _qa_model(tag):
    import yaml

    from vietmusicgraph.evaluation.extraction_benchmark import inference_settings

    config = yaml.safe_load((ROOT / "configs/corpus_model.yaml").read_text(encoding="utf-8"))
    if tag == "auto":
        tag = config["primary_model"]
    if tag.startswith(("qwen3:", "qwen3.5:")):
        config["disable_thinking"] = (tag,)
    model = inference_settings(ROOT, tag, ROOT / "data/cache/model_responses", config)
    if tag == config["primary_model"] and model.metadata["revision"] != config["primary_revision"]:
        raise ValueError("Configured primary Ollama revision differs from research configuration")
    return model


@router.post("/chat/query")
def chat(body: ChatRequest):
    view = _view(body.snapshot)
    if len(body.question.strip()) < 3:
        raise HTTPException(422, "Câu hỏi cần ít nhất ba ký tự.")
    _, result_path = network_rows(view, body.policy)
    snapshot = snapshot_path(body.snapshot)
    corpus = CORPUS_PATH
    analytics = result_path / "artist_metrics.json"
    tracked_files = (snapshot / "manifest.json", corpus / "manifest.json", analytics)
    try:
        stamps = tuple(path.stat().st_mtime_ns if path.is_file() else None for path in tracked_files)
        synthetic = view.manifest.get("source_rights_status", "").startswith("Synthetic")
        engine = _qa_engine(
            snapshot,
            corpus if stamps[1] and not synthetic else None,
            analytics if stamps[2] else None,
            body.policy,
            stamps,
        )
        from vietmusicgraph.graphrag.model_reasoning import production_answer

        tag = os.getenv("VMG_APP_MODEL")
        question = body.question.strip()
        result = None
        if tag and INFERENCE_LOCK.acquire(blocking=False):
            try:
                with file_lock(ROOT / "data/cache/ollama-inference.lock", timeout=0):
                    result = production_answer(engine, _qa_model(tag), question, max_hops=body.max_hops)
            except (ValueError, KeyError, TimeoutError, requests.RequestException):
                LOGGER.info("Using deterministic QA while the local model is busy or unavailable")
            finally:
                INFERENCE_LOCK.release()
        if result is None:
            result = production_answer(engine, None, question, max_hops=body.max_hops)
    except (ImportError, OSError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(503, "Không thể truy xuất đủ dữ liệu từ bộ chỉ mục cục bộ.") from error
    for item in result.get("sources", []):
        if item.get("type") == "analytics" and item.get("artifact"):
            item["artifact"] = "artist_metrics.json"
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
    ids.update(edge[key] for edge in edges for key in ("source", "target"))
    return {
        **result,
        "mode": result["execution_mode"],
        "text_retrieval": "lexical_and_dense" if engine.dense else "lexical" if engine.text_index else None,
        "graph": score_graph(view, body.policy, view.graph_for(sorted(ids), edges)),
    }


app = FastAPI(title="VietMusicGraph", version="1.0")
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
    if origin and origin not in expected:
        from fastapi.responses import JSONResponse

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
