"""CSV contract and run-isolated, idempotent Neo4j import."""
import csv
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from .models import Edge, Graph, Node, NODE_TYPES, SCHEMA
from .validation import validate_graph

NODE_FIELDS = ["id", "node_type", "name", "source_system", "source_url", "source_id", "is_fixture", "properties"]
EDGE_FIELDS = ["id", "source", "target", "relation", "source_url", "source_system", "evidence", "source_record", "context", "is_fixture",
               "confidence", "validation_status", "storage_rights", "provenance"]


def write_csv(path, rows, fields):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    import pandas as pd
    # Preserve IDs, empty labels, Unicode and literal strings like 'MIN' or 'NA'.
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8").to_dict("records")


def export_graph(graph, output):
    validate_graph(graph)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for node in sorted(graph.nodes.values(), key=lambda n: n.id):
        row = asdict(node)
        row["properties"] = json.dumps(node.properties, ensure_ascii=False, sort_keys=True)
        rows.append(row)
    write_csv(output / "nodes.csv", rows, NODE_FIELDS)
    edge_rows = []
    for edge in sorted(graph.edges.values(), key=lambda e: e.id):
        row = asdict(edge)
        row["provenance"] = json.dumps(edge.provenance, ensure_ascii=False, sort_keys=True)
        edge_rows.append(row)
    write_csv(output / "edges.csv", edge_rows, EDGE_FIELDS)


def load_graph(directory):
    graph = Graph()
    for row in read_csv(Path(directory) / "nodes.csv"):
        row["is_fixture"] = parse_bool(row["is_fixture"])
        row["properties"] = json.loads(row["properties"])
        if row["id"] in graph.nodes:
            raise ValueError("Duplicate node ID in CSV")
        graph.add_node(Node(**row))
    for row in read_csv(Path(directory) / "edges.csv"):
        row["is_fixture"] = parse_bool(row["is_fixture"])
        if "provenance" in row:
            row["provenance"] = json.loads(row["provenance"])
        if "confidence" in row:
            row["confidence"] = float(row["confidence"])
        if row["id"] in graph.edges:
            raise ValueError("Duplicate edge ID in CSV")
        graph.add_edge(Edge(**row))
    validate_graph(graph)
    return graph


def parse_bool(value):
    if value not in {"True", "False"}:
        raise ValueError("Boolean CSV value must be True or False")
    return value == "True"


def import_graph(driver, graph, *, run_id, database="neo4j", allow_fixtures=False, smoke=True):
    validate_graph(graph)
    if not graph.nodes:
        raise ValueError("Refusing empty graph import; live collection has not succeeded")
    if any(n.is_fixture for n in graph.nodes.values()) and not allow_fixtures:
        raise ValueError("Fixture import needs explicit --allow-fixtures")
    if any(n.source_system in {"custom", "wikidata", "apple_music", "itunes"} for n in graph.nodes.values()):
        from .usage import UsagePolicy
        from .validation import validate_verified_kg
        policy = UsagePolicy.load(Path(__file__).resolve().parents[2] / "config/source_rights.yaml")
        validate_verified_kg(graph, policy)
    if any(n.source_system == "spotify" and not n.is_fixture for n in graph.nodes.values()) or any(
            e.source_system == "spotify" and not e.is_fixture for e in graph.edges.values()):
        from .policy import require_spotify_graph_permission
        require_spotify_graph_permission()
    label = "VMGSmoke" if smoke else "VMGMain"
    digest = hashlib.sha256(json.dumps({
        "nodes": [asdict(n) for n in sorted(graph.nodes.values(), key=lambda n: n.id)],
        "edges": [asdict(e) for e in sorted(graph.edges.values(), key=lambda e: e.id)],
    }, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with driver.session(database=database) as session:
        session.run(f"CREATE CONSTRAINT vmg_{label.lower()}_identity IF NOT EXISTS "
                    f"FOR (n:{label}) REQUIRE (n.run_id, n.id) IS UNIQUE").consume()
        for relation in SCHEMA:
            session.run(f"CREATE CONSTRAINT vmg_{relation.lower()}_identity IF NOT EXISTS "
                        f"FOR ()-[r:{relation}]-() REQUIRE (r.run_id, r.id) IS UNIQUE").consume()
        # Small pilot is one transaction: a failed edge import rolls back its nodes.
        def write(tx):
            existing = tx.run(f"MATCH (n:{label} {{run_id:$run_id}}) RETURN count(n) AS nodes, "
                              "count(n.dataset_hash) AS tagged, collect(DISTINCT n.dataset_hash) AS hashes",
                              run_id=run_id).single()
            if existing["nodes"] and (existing["tagged"] != existing["nodes"] or existing["hashes"] != [digest]):
                raise ValueError("Run ID already contains different/unversioned data; choose a new run ID")
            for kind in NODE_TYPES:
                rows = []
                for node in graph.nodes.values():
                    if node.node_type == kind:
                        row = asdict(node)
                        row["properties_json"] = json.dumps(row.pop("properties"), ensure_ascii=False, sort_keys=True)
                        rows.append(row)
                if rows:
                    tx.run(f"UNWIND $rows AS row MERGE (n:{label}:{kind} {{run_id:$run_id,id:row.id}}) "
                           "SET n += row, n.dataset_hash=$dataset_hash", rows=rows, run_id=run_id, dataset_hash=digest).consume()
            for relation in SCHEMA:
                rows = []
                for edge in graph.edges.values():
                    if edge.relation == relation:
                        row = asdict(edge)
                        row["provenance_json"] = json.dumps(row.pop("provenance"), ensure_ascii=False, sort_keys=True)
                        rows.append(row)
                if rows:
                    result = tx.run(f"UNWIND $rows AS row MATCH (s:{label} {{run_id:$run_id,id:row.source}}) "
                                    f"MATCH (t:{label} {{run_id:$run_id,id:row.target}}) "
                                    f"MERGE (s)-[r:{relation} {{run_id:$run_id,id:row.id}}]->(t) "
                                    "SET r += row RETURN count(r) AS imported", rows=rows, run_id=run_id).single()
                    if result["imported"] != len(rows):
                        raise ValueError("Neo4j edge endpoint mismatch; import rolled back")
        session.execute_write(write)
        result = session.run(f"MATCH (n:{label} {{run_id:$run_id}}) "
                             "OPTIONAL MATCH (n)-[r {run_id:$run_id}]->() "
                             "RETURN count(DISTINCT n) AS nodes,count(DISTINCT r) AS edges", run_id=run_id).single()
        counts = dict(result)
        if counts != {"nodes": len(graph.nodes), "edges": len(graph.edges)}:
            raise ValueError(f"Run contains extra/stale data; use a new run ID: {counts}")
        return {"status": "imported_and_count_checked", "run_id": run_id, **counts}
