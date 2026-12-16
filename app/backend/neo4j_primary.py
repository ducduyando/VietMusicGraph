"""Read the verified local Neo4j namespace as the primary graph dataset."""

from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Lock

from vietmusicgraph.core.io import read_json
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.storage_projection import licensed_id, rights_projection

NAME = "neo4j_primary"
LOCK = Lock()


def enabled():
    return bool(os.getenv("VMG_APP_NEO4J_PRIMARY_RECEIPT"))


@lru_cache(maxsize=1)
def connection():
    from neo4j import GraphDatabase

    return GraphDatabase.driver(
        "bolt://127.0.0.1:17687",
        auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"]),
        connection_timeout=4,
        connection_acquisition_timeout=5,
    )


def read_rows(tx, scope):
    manifest = tx.run(
        "MATCH (m:VMGResearchSubsetReceipt {scope:$scope,verified:true}) "
        "RETURN m.digest AS digest,m.parent_digest AS parent,m.policy_digest AS policy,"
        "m.complete AS complete,m.authorization_digest AS authorization",
        scope=scope,
    ).single(strict=True)
    metadata = ",n.name AS name,n.source_metadata AS source_metadata" if manifest["authorization"] else ""
    nodes = tx.run(
        "MATCH (n:VMGResearchSubset {scope:$scope}) "
        f"RETURN n.id AS id,n.kind AS kind,n.source_urls AS source_urls{metadata} ORDER BY id",
        scope=scope,
    ).data()
    edges = tx.run(
        "MATCH (a:VMGResearchSubset {scope:$scope})-[r {scope:$scope}]->(b:VMGResearchSubset {scope:$scope}) "
        "RETURN r.id AS id,a.id AS source,b.id AS target,type(r) AS predicate,r.provenance AS provenance ORDER BY id",
        scope=scope,
    ).data()
    return manifest, nodes, edges


def execute_read(work, *args):
    from neo4j.exceptions import DriverError, Neo4jError

    try:
        with connection().session(database="neo4j", default_access_mode="READ") as session:
            return session.execute_read(work, *args)
    except (DriverError, Neo4jError) as exc:
        raise RuntimeError("Local Neo4j could not verify the requested namespace") from exc


@lru_cache(maxsize=1)
def _preview():
    from . import expanded
    from .views import ROOT

    if not enabled():
        raise FileNotFoundError("Neo4j primary dataset is not configured")
    receipt = read_json(Path(os.environ["VMG_APP_NEO4J_PRIMARY_RECEIPT"]))
    frozen = expanded.preview()
    parent = sha256(json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    scope = receipt["scope"]
    manifest, nodes, edges = execute_read(read_rows, scope)
    content = {
        "parent": receipt["snapshot"],
        "parent_sha256": parent,
        "policy_sha256": manifest["policy"],
        "nodes": nodes,
        "edges": edges,
    }
    if manifest["authorization"]:
        content["authorization_sha256"] = manifest["authorization"]
    digest = sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    policy_path = ROOT / "configs/source_rights.yaml"
    if (
        digest != manifest["digest"]
        or digest != receipt["projection_digest"]
        or manifest["parent"] != parent
        or manifest["authorization"] != receipt.get("authorization_sha256")
        or manifest["complete"] != receipt["complete"]
        or (not manifest["authorization"] and manifest["policy"] != sha256(policy_path.read_bytes()).hexdigest())
    ):
        raise ValueError("Neo4j namespace differs from the verified deployment")
    complete = manifest["complete"]
    project = frozen if complete else rights_projection(frozen, UsagePolicy.load(policy_path))[0]
    catalog = {(n["id"] if complete else licensed_id(n["id"])): n for n in frozen["nodes"]}
    evidence = {relationship_id(e): e for e in project["edges"]}
    graph_nodes = [
        {
            "id": n["id"],
            "type": n["kind"],
            "name": n["name"] if complete else catalog[n["id"]]["name"],
            "aliases": catalog[n["id"]].get("aliases"),
            "release_date": catalog[n["id"]].get("release_date") if complete else None,
            "source_urls": n["source_urls"],
            "run_id": scope,
        }
        for n in nodes
    ]
    graph_edges = [
        {
            **evidence[e["id"]],
            "source": e["source"],
            "target": e["target"],
            "relation": e["predicate"],
            "run_id": scope,
        }
        for e in edges
    ]
    return {"run_id": scope, "nodes": graph_nodes, "edges": graph_edges, "complete": complete}


def preview():
    with LOCK:
        return _preview()


@lru_cache(maxsize=1)
def view():
    from .views import SnapshotView

    graph = preview()
    return SnapshotView.from_preview(
        NAME, {"id": graph["run_id"], "source_rights_status": "Verified Neo4j storage scope"}, graph
    )


def path(view, source, target, policy, max_hops, relation):
    from .views import POLICIES

    if source == target:
        return view.path(source, target, policy, max_hops, relation)
    edges = {e["id"]: e for e in view.edges}
    excluded = [e["id"] for e in edges.values() if e["eligibility"] not in POLICIES[policy]]
    scope = view.manifest["id"]

    def read_path(tx):
        return tx.run(
            "MATCH (a:VMGResearchSubset {scope:$scope,id:$source}), "
            "(b:VMGResearchSubset {scope:$scope,id:$target}) "
            "MATCH p=shortestPath((a)-[*1..6]-(b)) "
            "WHERE all(n IN nodes(p) WHERE n.scope=$scope) "
            "AND all(r IN relationships(p) WHERE r.scope=$scope AND NOT r.id IN $excluded "
            "AND ($relation IS NULL OR type(r)=$relation)) "
            "AND length(p)<=$max_hops "
            "RETURN [n IN nodes(p)|n.id] AS nodes,[r IN relationships(p)|r.id] AS edges",
            scope=scope,
            source=source,
            target=target,
            relation=relation,
            max_hops=max_hops,
            excluded=excluded,
        ).single()

    row = execute_read(read_path)
    if row is None:
        return {**view.graph_for([], []), "found": False, "hops": None}
    return {
        **view.graph_for(row["nodes"], [edges[i] for i in row["edges"]]),
        "found": True,
        "hops": len(row["edges"]),
    }
