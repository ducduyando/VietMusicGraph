"""Explicitly requested private Neo4j pilot import; separate from verified KG."""
import hashlib
import json
from .models import NODE_TYPES, SCHEMA


def import_private_preview(driver, preview, *, database="neo4j"):
    semantic_scopes = {"v61_role_recovery", "v62_role_resolution"}
    valid_mode = (preview.get("scope") in semantic_scopes and preview.get("mode") == "semantic_role_preview") or (
        preview.get("scope") not in semantic_scopes and preview.get("mode") == "temporary_catalog_preview")
    if not valid_mode or not preview["nodes"] or (
            not preview["edges"] and not preview.get("catalog_associations")):
        raise ValueError("Expected a nonempty live catalog preview")
    if preview.get("scope") in semantic_scopes and preview.get("catalog_associations"):
        raise ValueError("Role recovery preview must not import catalog links")
    if any(n["type"] not in NODE_TYPES for n in preview["nodes"]):
        raise ValueError("Invalid node type")
    ids = {n["id"] for n in preview["nodes"]}
    if len(ids) != len(preview["nodes"]):
        raise ValueError("Duplicate node ID")
    if any(e["relation"] not in SCHEMA or e["source"] not in ids or e["target"] not in ids for e in preview["edges"]):
        raise ValueError("Invalid edge or endpoint")
    types = {n["id"]: n["type"] for n in preview["nodes"]}
    if any((types[e["source"]], types[e["target"]]) != SCHEMA[e["relation"]] or not e["evidence"] or not e["source_url"] for e in preview["edges"]):
        raise ValueError("Invalid edge direction or missing evidence")
    # Versioned run: the old album-only snapshot must remain immutable.
    scope = preview.get("scope")
    digest_payload = {"nodes": preview["nodes"], "edges": preview["edges"]}
    if scope in {"v61_role_competition", "v61_layered_role_recovery"}:
        digest_payload["catalog_associations"] = preview.get("catalog_associations", [])
    digest = hashlib.sha256(json.dumps(digest_payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if scope in {"v4_bfs", "v5_bfs"}:
        suffix = "-private-bfs-" + digest[:12]
    elif scope == "v6_role_competition":
        suffix = "-private-role-competition-" + digest[:12]
    elif scope == "v61_role_competition":
        suffix = "-private-v61-" + digest[:12]
    elif scope == "v61_role_recovery":
        suffix = "-private-role-recovery-" + digest[:12]
    elif scope == "v61_layered_role_recovery":
        suffix = "-private-layered-recovery-" + digest[:12]
    elif scope == "v62_role_resolution":
        suffix = "-private-role-resolution-" + digest[:12]
    elif scope == "selected_pilot_seeds":
        suffix = "-private-catalog-all-002"
    else:
        suffix = "-private-catalog-002"
    run_id = preview["run_id"] + suffix
    nodes = [{**n,"run_id":run_id,"dataset_hash":digest,"review_status":n["validation_status"],
              "usage_status":"private_pilot_user_requested_rights_unresolved"} for n in preview["nodes"]]
    edges = [{**e,"id":hashlib.sha256((e["source"]+"|"+e["relation"]+"|"+e["target"]).encode()).hexdigest(),
              "run_id":run_id,"dataset_hash":digest,"review_status":e["validation_status"],
              "usage_status":"private_pilot_user_requested_rights_unresolved"} for e in preview["edges"]]
    catalog = preview.get("catalog_associations", []) if scope in {
        "v61_role_competition", "v61_layered_role_recovery"} else []
    if any(a.get("artist_id") not in ids or a.get("track_id") not in ids or
           types.get(a.get("artist_id")) != "Artist" or types.get(a.get("track_id")) != "Song" or
           not all(a.get(k) for k in ("source_url", "evidence", "relation_status", "storage_rights"))
           for a in catalog):
        raise ValueError("Invalid catalog association or endpoint")
    if len(catalog) != len({(a["artist_id"], a["track_id"]) for a in catalog}):
        raise ValueError("Duplicate catalog association")
    catalog_rows = [{**a, "run_id": run_id,
                     "id": hashlib.sha256((a["artist_id"] + "|CATALOG|" + a["track_id"]).encode()).hexdigest(),
                     "layer": "catalog", "usage_status": "private_pilot_rights_pending"} for a in catalog]
    with driver.session(database=database) as session:
        session.run("CREATE CONSTRAINT vmg_private_preview_identity IF NOT EXISTS FOR (n:VMGPreview) REQUIRE (n.run_id,n.id) IS UNIQUE").consume()
        def write(tx):
            old = tx.run("MATCH (n:VMGPreview {run_id:$run_id}) RETURN count(n) AS nodes,collect(DISTINCT n.dataset_hash) AS hashes",run_id=run_id).single()
            if old["nodes"] and (old["nodes"] != len(nodes) or old["hashes"] != [digest]):
                raise ValueError("Existing private run has different data; choose a new run ID")
            for kind in NODE_TYPES:
                rows = [n for n in nodes if n["type"] == kind]
                if rows:
                    tx.run(f"UNWIND $rows AS row MERGE (n:VMGPreview:VMGSmoke:{kind} {{run_id:row.run_id,id:row.id}}) SET n += row",rows=rows).consume()
            for relation in SCHEMA:
                rows = [e for e in edges if e["relation"] == relation]
                if rows:
                    count = tx.run(f"UNWIND $rows AS row MATCH (s:VMGPreview {{run_id:row.run_id,id:row.source}}) "
                                   f"MATCH (t:VMGPreview {{run_id:row.run_id,id:row.target}}) "
                                   f"MERGE (s)-[r:{relation} {{run_id:row.run_id,id:row.id}}]->(t) "
                                   "SET r += row RETURN count(r) AS imported",rows=rows).single()["imported"]
                    if count != len(rows):
                        raise ValueError("Missing edge endpoint")
            if catalog_rows:
                count = tx.run("UNWIND $rows AS row MATCH (s:VMGPreview {run_id:row.run_id,id:row.artist_id}) "
                               "MATCH (t:VMGPreview {run_id:row.run_id,id:row.track_id}) "
                               "MERGE (s)-[r:VMGCatalogLink {run_id:row.run_id,id:row.id}]->(t) "
                               "SET r += row RETURN count(r) AS imported", rows=catalog_rows).single()["imported"]
                if count != len(catalog_rows):
                    raise ValueError("Missing catalog endpoint")
        session.execute_write(write)
        if scope in {"v61_role_competition", "v61_layered_role_recovery"}:
            result = session.run("MATCH (n:VMGPreview {run_id:$run_id}) OPTIONAL MATCH (n)-[r {run_id:$run_id}]->() "
                                 "RETURN count(DISTINCT n) AS nodes, "
                                 "count(DISTINCT CASE WHEN type(r) <> 'VMGCatalogLink' THEN r END) AS edges, "
                                 "count(DISTINCT CASE WHEN type(r) = 'VMGCatalogLink' THEN r END) AS catalog_associations",
                                 run_id=run_id).single()
        else:
            result = session.run("MATCH (n:VMGPreview {run_id:$run_id}) OPTIONAL MATCH (n)-[r {run_id:$run_id}]->() "
                                 "RETURN count(DISTINCT n) AS nodes,count(DISTINCT r) AS edges",run_id=run_id).single()
        counts = dict(result)
        expected = {"nodes":len(nodes),"edges":len(edges)}
        if scope in {"v61_role_competition", "v61_layered_role_recovery"}:
            expected["catalog_associations"] = len(catalog_rows)
        if counts != expected:
            raise ValueError("Database count mismatch after private import")
        return {"status":"private_preview_imported", "run_id":run_id, **counts,
                "edges_by_relation":preview["metrics"]["edges_by_relation"],
                "completed_seed_profiles":preview["metrics"].get("completed_seed_profiles",1),
                "seed_failures":preview["metrics"].get("seed_failures",[]),
                "featured_title_candidates_needing_review":len(preview.get("feature_review_candidates",[]))}
