#!/usr/bin/env python3
"""Independently verify node/edge counts and absence of catalog links in a role run."""
import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v6.1-role-recovery-001")
    args = parser.parse_args()
    folder = ROOT / "data/runs" / args.run_id
    receipt = json.loads((folder / "import_receipt.json").read_text(encoding="utf-8"))
    metrics = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
    load_dotenv(ROOT / ".env", override=False)
    user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
    if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
        parser.error("Neo4j credentials missing")
    with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                              connection_timeout=8) as driver:
        with driver.session(database=os.getenv("NEO4J_DATABASE") or "neo4j") as session:
            run_id = receipt["run_id"]
            nodes = session.run("MATCH (n:VMGPreview {run_id:$run_id}) RETURN count(n) AS total",
                                run_id=run_id).single()["total"]
            rows = session.run("MATCH ()-[r {run_id:$run_id}]->() "
                               "RETURN type(r) AS relation,count(r) AS total ORDER BY relation",
                               run_id=run_id).data()
    counts = {row["relation"]: row["total"] for row in rows}
    catalog_links = counts.pop("VMGCatalogLink", 0)
    expected = metrics["edges_by_relation"]
    verified = nodes == metrics["nodes"] and counts == {key: value for key, value in expected.items() if value} \
        and catalog_links == 0
    result = {"run_id": receipt["run_id"], "nodes": nodes, "edges": sum(counts.values()),
              "edges_by_relation": counts, "catalog_links": catalog_links,
              "matches_export": verified}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not verified:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
