#!/usr/bin/env python3
"""Independently count a completed v6.1 private Neo4j preview."""
import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v6.1-preview-001")
    args = parser.parse_args()
    out = ROOT / "data/runs" / args.run_id
    receipt = json.loads((out / "import_receipt.json").read_text(encoding="utf-8"))
    metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
    load_dotenv(ROOT / ".env", override=False)
    user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
    if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
        parser.error("Neo4j credentials missing")
    with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                              connection_timeout=8) as driver:
        with driver.session(database=os.getenv("NEO4J_DATABASE") or "neo4j") as session:
            run_id = receipt["run_id"]
            nodes = session.run("MATCH (n:VMGPreview {run_id:$run_id}) RETURN count(n) AS count",
                                run_id=run_id).single()["count"]
            relations = session.run("MATCH ()-[r {run_id:$run_id}]->() "
                                    "RETURN type(r) AS relation,count(r) AS count ORDER BY relation",
                                    run_id=run_id).data()
    counts = {row["relation"]: row["count"] for row in relations}
    catalog = counts.pop("VMGCatalogLink", 0)
    semantic = sum(counts.values())
    expected_catalog = metrics.get("catalog_links_in_discovery_layer",
                                   metrics.get("catalog_associations_materialized", 0))
    expected = (metrics["nodes"], metrics["semantic_edges"], expected_catalog)
    actual = (nodes, semantic, catalog)
    report = {"run_id": receipt["run_id"], "nodes": nodes, "semantic_edges": semantic,
              "catalog_associations": catalog, "semantic_edges_by_relation": counts,
              "matches_export": actual == expected}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if actual != expected:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
