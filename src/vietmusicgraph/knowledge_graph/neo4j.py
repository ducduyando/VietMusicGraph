"""Idempotent Neo4j snapshot import with a separate readback session."""

import hashlib
import json
from urllib.parse import urlsplit

from vietmusicgraph.core.rights import UsageBlocked

from .contracts import DataRightsStatus
from .evidence import edge_evidence
from .schema import NODE_TYPES, SCHEMA, relationship_id, validate_preview
from .snapshot import read_preview, verify_run


def require_storage(preview, policy):
    if preview.get("is_fixture"):
        raise UsageBlocked("Synthetic graph fixtures are excluded from database import")
    for row in preview["edges"]:
        if any(
            record["storage_rights"]
            not in {DataRightsStatus.PERMITTED, DataRightsStatus.ATTRIBUTION_REQUIRED}
            for record in edge_evidence(row)
        ):
            raise UsageBlocked("Graph includes relationships pending durable-storage or attribution review")
    for row in preview["nodes"] + preview["edges"]:
        if any(row.get(field) for field in ("itunes_artist_id", "itunes_track_id", "itunes_collection_id")):
            policy.require("itunes", "kg_storage")
        urls = (
            row.get("source_urls", [])
            if "type" in row
            else [record["source_url"] for record in edge_evidence(row)]
        )
        if not urls:
            raise UsageBlocked("Graph includes a node without source provenance")
        for url in urls:
            host = urlsplit(url).hostname or ""
            if host == "itunes.apple.com":
                system = "itunes"
            elif host == "music.apple.com":
                system = "apple_music"
            elif host in {"www.wikidata.org", "wikidata.org"}:
                system = "wikidata"
            elif host.endswith(".wikipedia.org"):
                system = "wikipedia"
            elif host == "musicbrainz.org":
                system = "musicbrainz"
            else:
                raise UsageBlocked("Graph source lacks a registered durable-storage policy")
            policy.require(system, "kg_storage")


def import_rebuild(driver, preview, *, database="neo4j", policy):
    if preview.get("scope") != "fresh_rebuild_v1_private":
        raise ValueError("Wrong preview scope")
    validate_preview(preview)
    require_storage(preview, policy)
    return _import_snapshot(driver, preview, database=database, label="VMGRebuildV1")


def import_knowledge_graph(driver, directory, *, database="neo4j", policy):
    manifest = verify_run(directory)
    if manifest["id"] != "G3-semantic-corrected":
        raise ValueError("Expected the official Knowledge Graph export")
    preview = read_preview(directory / "preview.json")
    validate_preview(preview)
    require_storage(preview, policy)
    return _import_snapshot(driver, preview, database=database, label="VMGKnowledgeGraph")


def _import_snapshot(driver, preview, *, database, label):
    run_id = preview["run_id"]
    nodes, edges = preview["nodes"], preview["edges"]
    digest = hashlib.sha256(
        json.dumps([nodes, edges], sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()

    def props(row):
        return {
            key: json.dumps(value, ensure_ascii=False)
            if isinstance(value, dict)
            or isinstance(value, list)
            and any(isinstance(v, (dict, list)) for v in value)
            else value
            for key, value in row.items()
        }

    node_rows = [{**props(n), "dataset_hash": digest} for n in nodes]
    edge_rows = []
    for edge in edges:
        row = {**props(edge), "dataset_hash": digest, "edge_id": relationship_id(edge)}
        if "evidence_records" in edge:
            row["evidence_records"] = json.dumps(edge["evidence_records"], ensure_ascii=False)
        edge_rows.append(row)
    with driver.session(database=database) as session:
        session.run(
            f"CREATE CONSTRAINT {label}_identity IF NOT EXISTS FOR (n:{label}) REQUIRE (n.run_id,n.id) IS UNIQUE"
        ).consume()

        session.run(
            "CREATE CONSTRAINT vmg_snapshot_run IF NOT EXISTS FOR (n:VMGSnapshotImport) REQUIRE n.run_id IS UNIQUE"
        ).consume()

        def write(tx):
            locked = tx.run(
                "MERGE (s:VMGSnapshotImport {run_id:$run_id}) "
                "ON CREATE SET s.dataset_hash=$digest "
                "SET s.lock_marker=true RETURN s.dataset_hash = $digest AS matches",
                run_id=run_id,
                digest=digest,
            ).single()
            if not locked["matches"]:
                raise ValueError("Existing import manifest differs; choose new run ID")
            old = tx.run(
                f"MATCH (n:{label} {{run_id:$run_id}}) RETURN count(n) AS count, collect(DISTINCT n.dataset_hash) AS hashes",
                run_id=run_id,
            ).single()
            if old["count"] and (old["count"] != len(nodes) or old["hashes"] != [digest]):
                raise ValueError("Existing run differs; choose new run ID")
            for kind in NODE_TYPES:
                rows = [n for n in node_rows if n["type"] == kind]
                if rows:
                    tx.run(
                        f"UNWIND $rows AS row MERGE (n:{label}:{kind} {{run_id:row.run_id,id:row.id}}) SET n += row",
                        rows=rows,
                    ).consume()
            for rel in SCHEMA:
                rows = [e for e in edge_rows if e["relation"] == rel]
                if rows:
                    imported = tx.run(
                        f"UNWIND $rows AS row MATCH (a:{label} {{run_id:row.run_id,id:row.source}}) "
                        f"MATCH (b:{label} {{run_id:row.run_id,id:row.target}}) "
                        f"MERGE (a)-[r:{rel} {{run_id:row.run_id,edge_id:row.edge_id}}]->(b) "
                        "SET r += row RETURN count(r) AS imported",
                        rows=rows,
                    ).single()["imported"]
                    if imported != len(rows):
                        raise ValueError("Missing endpoints")

        session.execute_write(write)
    with driver.session(database=database) as reader:
        count = reader.run(
            f"MATCH (n:{label} {{run_id:$run_id}}) OPTIONAL MATCH (n)-[r {{run_id:$run_id}}]->(b:{label} {{run_id:$run_id}}) "
            "RETURN count(DISTINCT n) AS nodes, count(DISTINCT r) AS edges",
            run_id=run_id,
        ).single()
        receipt = {
            "run_id": run_id,
            "nodes": count["nodes"],
            "edges": count["edges"],
            "dataset_hash": digest,
            "status": "imported_and_read_back",
        }
        if (receipt["nodes"], receipt["edges"]) != (len(nodes), len(edges)):
            raise ValueError("Neo4j count verification failed")
        if label == "VMGKnowledgeGraph":
            from collections import Counter

            rows = reader.run(
                f"MATCH (a:{label} {{run_id:$run_id}})-[r {{run_id:$run_id}}]->(b:{label} {{run_id:$run_id}}) "
                "RETURN type(r) AS relation, count(r) AS count",
                run_id=run_id,
            )
            by_type = {row["relation"]: row["count"] for row in rows}
            if by_type != Counter(edge["relation"] for edge in edges):
                raise ValueError("Neo4j predicate readback differs from the manifest")
            receipt["relation_types"] = len(by_type)
            receipt["relationships_by_type"] = by_type
        return receipt
