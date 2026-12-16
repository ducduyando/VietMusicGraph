"""Read bounded neighborhoods from a Neo4j copy of an Atlas snapshot."""

from functools import lru_cache
import os
from pathlib import Path

from vietmusicgraph.knowledge_graph.atlas_wikipedia import graph_id
from .views import POLICIES, _public_edge, _public_node


NEIGHBORHOOD = """
MATCH (root:VMGRebuildV1 {run_id: $run_id, id: $id, dataset_hash: $dataset_hash})
CALL (root) {
    MATCH (root)-[edge]-(neighbor:VMGRebuildV1)
    WHERE edge.run_id = $run_id AND neighbor.run_id = $run_id
      AND edge.dataset_hash = $dataset_hash AND neighbor.dataset_hash = $dataset_hash
      AND edge.validation_status IN $statuses
      AND ($relation IS NULL OR type(edge) = $relation)
      AND ($kind IS NULL OR neighbor.type = $kind)
      AND ($community_ids IS NULL OR neighbor.id IN $community_ids)
    WITH DISTINCT edge, neighbor
    ORDER BY edge.validation_status = 'inferred_candidate', type(edge), coalesce(edge.atlas_edge_id, edge.edge_id)
    RETURN collect({node: neighbor, edge: edge}) AS matches
}
RETURN properties(root) AS root, size(matches) AS available,
       [link IN matches[..$limit] | {node: properties(link.node), edge: properties(link.edge)}] AS links
"""


class AuraReadError(RuntimeError):
    """The configured Neo4j snapshot could not serve a graph slice."""


@lru_cache(maxsize=1)
def _connection(config_path):
    import certifi
    from dotenv import dotenv_values
    from neo4j import GraphDatabase

    config = dotenv_values(Path(config_path))
    username = config.get("NEO4J_USERNAME") or config.get("NEO4J_USER")
    if not all((config.get("NEO4J_URI"), username, config.get("NEO4J_PASSWORD"))):
        raise ValueError("Neo4j credentials are incomplete")
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    driver = GraphDatabase.driver(
        config["NEO4J_URI"],
        auth=(username, config["NEO4J_PASSWORD"]),
        connection_timeout=4,
        connection_acquisition_timeout=5,
        max_connection_pool_size=8,
    )
    return driver, config.get("NEO4J_DATABASE") or "neo4j"


def aura_neighborhood(view, identifier, policy, limit, relation, kind, community_ids):
    from neo4j import Query, READ_ACCESS
    from neo4j.exceptions import DriverError, Neo4jError

    config_path = os.environ["VMG_APP_NEO4J_ENV_FILE"]
    mixed = os.getenv("VMG_APP_NEO4J_WIKI_ONLY") == "1"
    if mixed:
        local = view.neighborhood(identifier, policy, 1, limit, relation, kind, community_ids)
        wiki = [e for e in local["edges"] if e["source_rights"] == "CC-BY-SA_attribution_required"]
        if not wiki:
            return {**local, "data_source": "snapshot"}
    driver, database = _connection(config_path)
    statuses = ["source_supported_candidate", "human_verified"]
    if policy == "working":
        statuses.append("inferred_candidate")
    try:
        with driver.session(database=database, default_access_mode=READ_ACCESS) as session:
            row = session.run(
                Query(NEIGHBORHOOD, timeout=4),
                id=graph_id(identifier) if mixed else identifier,
                run_id=view.manifest["id"],
                dataset_hash=os.environ["VMG_APP_NEO4J_DATASET_HASH"],
                statuses=statuses,
                relation=relation,
                kind=kind,
                community_ids=None
                if community_ids is None
                else sorted(map(graph_id, community_ids))
                if mixed
                else sorted(community_ids),
                limit=limit,
            ).single()
    except (DriverError, Neo4jError) as exc:
        raise AuraReadError(type(exc).__name__) from exc
    if row is None:
        raise ValueError("Neo4j run or dataset hash does not match the Atlas snapshot")
    if mixed:
        actual = {link["edge"]["atlas_edge_id"]: link for link in row["links"]}
        live = []
        for edge in wiki:
            link = actual[edge["id"]]
            remote = dict(link["edge"])
            if (remote["source"], remote["target"], remote["relation"]) != (
                graph_id(edge["source"]),
                graph_id(edge["target"]),
                edge["relation"],
            ):
                raise ValueError("Wikipedia slice mismatch")
            remote.update(source=edge["source"], target=edge["target"], edge_id=edge["id"])
            live.append(_public_edge(remote))
        live_by_id = {e["id"]: e for e in live}
        return {
            **local,
            "edges": [live_by_id.get(e["id"], e) for e in local["edges"]],
            "data_source": "neo4j" if len(live) == len(local["edges"]) else "hybrid",
        }
    nodes = {identifier: _public_node(row["root"])}
    edges = []
    for link in row["links"]:
        edge = _public_edge(link["edge"])
        if edge["eligibility"] in POLICIES[policy]:
            node = _public_node(link["node"])
            nodes[node["id"]] = node
            edges.append(edge)
    return {
        "snapshot": view.name,
        "nodes": list(nodes.values()),
        "edges": edges,
        "omitted_edges": max(0, row["available"] - len(row["links"])),
        "data_source": "neo4j",
    }
