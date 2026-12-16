"""Import the rights-cleared, minimal projection of the official Knowledge Graph."""

import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from neo4j import GraphDatabase

from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.core.rights import UsageBlocked, UsagePolicy
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.neo4j import require_storage
from vietmusicgraph.knowledge_graph.schema import SCHEMA, relationship_id
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run

LABEL = "VMGResearchSubset"
BATCH_SIZE = 500


def batches(rows):
    for start in range(0, len(rows), BATCH_SIZE):
        yield rows[start : start + BATCH_SIZE]


def provenance(records):
    return json.dumps(
        sorted(
            {
                (
                    record["source_url"],
                    str(
                        record.get("source_revision")
                        or parse_qs(urlsplit(record["source_url"]).query).get("oldid", [""])[0]
                    ),
                    record.get("source_license") or record["storage_rights"],
                )
                for record in records
            }
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    )


def project(preview, policy):
    nodes = {row["id"]: row for row in preview["nodes"]}
    edge_rows = []
    incident = set()
    exclusions = Counter()
    for edge in preview["edges"]:
        left, right = edge["source"], edge["target"]
        try:
            require_storage(
                {
                    "nodes": [nodes[left], nodes[right]],
                    "edges": [edge],
                    "is_fixture": preview.get("is_fixture", False),
                },
                policy,
            )
        except UsageBlocked as exc:
            exclusions[str(exc)] += 1
            continue
        incident.update((left, right))
        edge_rows.append(
            {
                "id": relationship_id(edge),
                "source": left,
                "target": right,
                "predicate": edge["relation"],
                "provenance": provenance(edge_evidence(edge)),
            }
        )
    node_rows = [
        {"id": key, "kind": nodes[key]["type"], "source_urls": sorted(set(nodes[key]["source_urls"]))}
        for key in sorted(incident)
    ]
    return node_rows, sorted(edge_rows, key=lambda row: row["id"]), exclusions


def example_pair(node_ids, edges):
    links = defaultdict(set)
    for row in edges:
        links[row["source"]].add(row["target"])
        links[row["target"]].add(row["source"])
    for start in node_ids:
        queue = deque([(start, 0)])
        seen = {start}
        while queue:
            current, distance = queue.popleft()
            if distance == 2:
                return start, current, distance
            for nxt in sorted(links[current] - seen):
                seen.add(nxt)
                queue.append((nxt, distance + 1))
    return None


def store(tx, scope, digest, nodes, edges):
    lock = tx.run(
        "MERGE (m:VMGResearchSubsetReceipt {scope:$scope}) "
        "ON CREATE SET m.digest=$digest SET m.digest=m.digest RETURN m.digest AS digest",
        scope=scope,
        digest=digest,
    ).single(strict=True)
    if lock["digest"] != digest:
        raise ValueError("Existing subset digest differs")
    for batch in batches(nodes):
        tx.run(
            "UNWIND $rows AS row MERGE (n:VMGResearchSubset {scope:$scope,id:row.id}) "
            "SET n.kind=row.kind,n.source_urls=row.source_urls",
            rows=batch,
            scope=scope,
        ).consume()
    for predicate in sorted({r["predicate"] for r in edges}):
        if predicate not in SCHEMA:
            raise ValueError("Invalid relationship type")
        rows = [r for r in edges if r["predicate"] == predicate]
        for batch in batches(rows):
            count = tx.run(
                "UNWIND $rows AS row MATCH (a:VMGResearchSubset {scope:$scope,id:row.source}), "
                "(b:VMGResearchSubset {scope:$scope,id:row.target}) "
                f"MERGE (a)-[r:{predicate} {{scope:$scope,id:row.id}}]->(b) "
                "SET r.provenance=row.provenance RETURN count(r) AS n",
                rows=batch,
                scope=scope,
            ).single(strict=True)["n"]
            if count != len(batch):
                raise ValueError("Import endpoint mismatch")


def readback(session, scope, nodes, edges):
    observed_nodes = session.run(
        "MATCH (n:VMGResearchSubset {scope:$scope}) "
        "RETURN n.id AS id,n.kind AS kind,n.source_urls AS source_urls ORDER BY id",
        scope=scope,
    ).data()
    observed_edges = session.run(
        "MATCH (a:VMGResearchSubset {scope:$scope})-[r {scope:$scope}]->(b:VMGResearchSubset {scope:$scope}) "
        "RETURN r.id AS id,a.id AS source,b.id AS target,type(r) AS predicate,r.provenance AS provenance ORDER BY id",
        scope=scope,
    ).data()
    if observed_nodes != nodes or observed_edges != edges:
        raise ValueError("Independent readback differs from the authorized projection")
    pair = example_pair([row["id"] for row in nodes], edges)
    if not pair:
        raise ValueError("Expected a multi-hop example in this projection")
    start, end, distance = pair
    path = (
        session.run(
            "MATCH (a:VMGResearchSubset {scope:$scope,id:$start}),(b:VMGResearchSubset {scope:$scope,id:$end}) "
            "MATCH p=(a)-[*2..4]-(b) WHERE all(n IN nodes(p) WHERE n.scope=$scope) "
            "AND all(r IN relationships(p) WHERE r.scope=$scope) "
            "RETURN [n IN nodes(p)|n.id] AS nodes,[r IN relationships(p)|r.id] AS edges,length(p) AS hops "
            "ORDER BY hops LIMIT 1",
            scope=scope,
            start=start,
            end=end,
        )
        .single(strict=True)
        .data()
    )
    index = {row["id"]: {row["source"], row["target"]} for row in edges}
    if (
        path["hops"] != distance
        or (path["nodes"][0], path["nodes"][-1]) != (start, end)
        or len(path["nodes"]) != distance + 1
        or len(path["edges"]) != distance
        or any(
            index[key] != {a, b}
            for key, a, b in zip(path["edges"], path["nodes"][:-1], path["nodes"][1:], strict=True)
        )
    ):
        raise ValueError("Multi-hop readback differs from the scoped projection")
    return path


def run(args):
    manifest = verify_run(args.snapshot)
    if manifest["id"] != "G3-semantic-corrected":
        raise ValueError("Expected the official snapshot")
    preview = read_preview(args.snapshot / "preview.json")
    return import_verified_preview(
        preview, manifest["id"], manifest["checksums"]["preview.json"], args.policy, args.output
    )


def import_verified_preview(
    preview,
    snapshot_id,
    snapshot_digest,
    policy_path,
    output,
    *,
    licensed_projection=False,
    require_complete=False,
):
    policy = UsagePolicy.load(policy_path)
    if require_complete:
        require_storage(preview, policy)
    if licensed_projection:
        from vietmusicgraph.knowledge_graph.storage_projection import rights_projection

        licensed, exclusions = rights_projection(preview, policy)
        nodes, edges, remaining = project(licensed, policy)
        if remaining:
            raise ValueError("Licensed projection still contains blocked records")
        incident = {row["id"] for row in nodes}
        nodes.extend(
            {"id": row["id"], "kind": row["type"], "source_urls": row["source_urls"]}
            for row in licensed["nodes"]
            if row["id"] not in incident
        )
        nodes.sort(key=lambda row: row["id"])
    else:
        nodes, edges, exclusions = project(preview, policy)
        if require_complete:
            incident = {row["id"] for row in nodes}
            nodes.extend(
                {"id": row["id"], "kind": row["type"], "source_urls": sorted(set(row["source_urls"]))}
                for row in preview["nodes"]
                if row["id"] not in incident
            )
            nodes.sort(key=lambda row: row["id"])
    if len({row["id"] for row in edges}) != len(edges):
        raise ValueError("Duplicate scoped relationship IDs")
    if require_complete and (len(nodes), len(edges)) != (len(preview["nodes"]), len(preview["edges"])):
        raise ValueError("Complete Neo4j deployment requires every source record to pass the storage gate")
    data = {
        "parent": snapshot_id,
        "parent_sha256": snapshot_digest,
        "policy_sha256": sha256(policy_path),
        "nodes": nodes,
        "edges": edges,
    }
    digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    scope = (
        "vmg-neo4j-primary-" + digest[:20]
        if licensed_projection or require_complete
        else ("vmg-licensed-minimal-" + digest[:20])
    )
    atomic_json(output / "authorized_subset.json", {**data, "scope": scope, "sha256": digest})
    with GraphDatabase.driver(
        "bolt://127.0.0.1:17687", auth=(os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"])
    ) as driver:
        with driver.session(database="neo4j") as writer:
            writer.run(
                "CREATE CONSTRAINT vmg_subset_node IF NOT EXISTS FOR (n:VMGResearchSubset) "
                "REQUIRE (n.scope,n.id) IS UNIQUE"
            ).consume()
            writer.run(
                "CREATE CONSTRAINT vmg_subset_scope IF NOT EXISTS FOR (n:VMGResearchSubsetReceipt) "
                "REQUIRE n.scope IS UNIQUE"
            ).consume()
            writer.run(
                "CREATE INDEX vmg_subset_kind IF NOT EXISTS FOR (n:VMGResearchSubset) ON (n.scope,n.kind)"
            ).consume()
            for predicate in sorted({r["predicate"] for r in edges}):
                if predicate not in SCHEMA:
                    raise ValueError("Invalid relationship type")
                writer.run(
                    f"CREATE CONSTRAINT vmg_subset_rel_{predicate.lower()} IF NOT EXISTS "
                    f"FOR ()-[r:{predicate}]-() REQUIRE (r.scope,r.id) IS UNIQUE"
                ).consume()
            writer.run("CALL db.awaitIndexes(60)").consume()
            writer.execute_write(store, scope, digest, nodes, edges)
        with driver.session(database="neo4j", default_access_mode="READ") as reader:
            path = reader.execute_read(readback, scope, nodes, edges)
        with driver.session(database="neo4j") as publisher:
            publisher.run(
                "MATCH (m:VMGResearchSubsetReceipt {scope:$scope,digest:$digest}) "
                "SET m.verified=true,m.parent_digest=$parent,m.policy_digest=$policy,m.complete=$complete "
                "RETURN m.scope AS scope",
                scope=scope,
                digest=digest,
                parent=snapshot_digest,
                policy=data["policy_sha256"],
                complete=require_complete,
            ).single(strict=True)
    counts = Counter(row["predicate"] for row in edges)
    official = Counter(row["relation"] for row in preview["edges"])
    receipt = {
        "scope": scope,
        "snapshot": snapshot_id,
        "projection_digest": digest,
        "candidate_sha256": snapshot_digest,
        "policy_sha256": data["policy_sha256"],
        "batch_size": BATCH_SIZE,
        "complete": require_complete,
        "official": {
            "nodes": len(preview["nodes"]),
            "edges": len(preview["edges"]),
            "relation_types": len(official),
        },
        "readback": {"nodes": len(nodes), "edges": len(edges), "relation_types": len(counts)},
        "missing": {
            "nodes": len(preview["nodes"]) - len(nodes),
            "edges": len(preview["edges"]) - len(edges),
            "relation_types": len(official) - len(counts),
        },
        "per_predicate": {k: {"official": n, "imported": counts[k]} for k, n in sorted(official.items())},
        "edge_exclusions": dict(exclusions),
        "multi_hop": path,
        "all_scoped_rows_match": True,
    }
    atomic_json(output / "readback.json", receipt)
    print(json.dumps({**receipt, "multi_hop": {"hops": path["hops"]}}, ensure_ascii=False))
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("snapshot", "policy", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    run(parser.parse_args())
