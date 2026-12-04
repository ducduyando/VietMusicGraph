"""Idempotent namespace import for the fresh six-node/thirteen-edge schema."""
import hashlib
import json

from .rebuild_v1 import NODE_TYPES, SCHEMA


def import_rebuild(driver, preview, *, database="neo4j"):
    if preview.get("scope") != "fresh_rebuild_v1_private":
        raise ValueError("Wrong preview scope")
    run_id = preview["run_id"]
    nodes, edges = preview["nodes"], preview["edges"]
    ids = {n["id"]: n["type"] for n in nodes}
    if len(ids) != len(nodes) or any(kind not in NODE_TYPES for kind in ids.values()):
        raise ValueError("Invalid or duplicate nodes")
    seen = set()
    for e in edges:
        rel = e["relation"]
        context = e.get("stage_scope") or e.get("competition_id") or ""
        key = (e["source"], rel, e["target"], context)
        if rel not in SCHEMA or e["source"] not in ids or e["target"] not in ids or key in seen:
            raise ValueError("Invalid, duplicate or dangling edge")
        seen.add(key)
        source_kinds, target_kind = SCHEMA[rel]
        if ids[e["source"]] not in source_kinds or ids[e["target"]] != target_kind:
            raise ValueError("Bad edge direction")
        if not all(e.get(k) for k in ("source_url", "source_record", "evidence", "attribution_method",
                                          "validation_status", "storage_rights")):
            raise ValueError("Missing provenance")
    digest = hashlib.sha256(json.dumps([nodes, edges], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    node_rows = [{**n, "dataset_hash": digest} for n in nodes]
    edge_rows = [{**e, "dataset_hash": digest,
                  "edge_id": hashlib.sha256(json.dumps((e["source"], e["relation"], e["target"],
                                                        e.get("stage_scope") or e.get("competition_id") or "")).encode()).hexdigest()}
                 for e in edges]
    with driver.session(database=database) as session:
        session.run("CREATE CONSTRAINT vmg_rebuild_v1_identity IF NOT EXISTS FOR (n:VMGRebuildV1) REQUIRE (n.run_id,n.id) IS UNIQUE").consume()

        def write(tx):
            old = tx.run("MATCH (n:VMGRebuildV1 {run_id:$run_id}) RETURN count(n) AS count, collect(DISTINCT n.dataset_hash) AS hashes",
                         run_id=run_id).single()
            if old["count"] and (old["count"] != len(nodes) or old["hashes"] != [digest]):
                raise ValueError("Existing run differs; choose new run ID")
            for kind in NODE_TYPES:
                rows = [n for n in node_rows if n["type"] == kind]
                if rows:
                    tx.run(f"UNWIND $rows AS row MERGE (n:VMGRebuildV1:{kind} {{run_id:row.run_id,id:row.id}}) SET n += row",
                           rows=rows).consume()
            for rel in SCHEMA:
                rows = [e for e in edge_rows if e["relation"] == rel]
                if rows:
                    imported = tx.run(f"UNWIND $rows AS row MATCH (a:VMGRebuildV1 {{run_id:row.run_id,id:row.source}}) "
                                      f"MATCH (b:VMGRebuildV1 {{run_id:row.run_id,id:row.target}}) "
                                      f"MERGE (a)-[r:{rel} {{run_id:row.run_id,edge_id:row.edge_id}}]->(b) "
                                      "SET r += row RETURN count(r) AS imported", rows=rows).single()["imported"]
                    if imported != len(rows):
                        raise ValueError("Missing endpoints")
        session.execute_write(write)
        count = session.run("MATCH (n:VMGRebuildV1 {run_id:$run_id}) OPTIONAL MATCH (n)-[r {run_id:$run_id}]->() "
                            "RETURN count(DISTINCT n) AS nodes, count(DISTINCT r) AS edges", run_id=run_id).single()
        receipt = {"run_id": run_id, "nodes": count["nodes"], "edges": count["edges"], "dataset_hash": digest,
                   "status": "private_preview_imported"}
        if (receipt["nodes"], receipt["edges"]) != (len(nodes), len(edges)):
            raise ValueError("Neo4j count verification failed")
        return receipt
