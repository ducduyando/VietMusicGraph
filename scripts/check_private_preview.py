#!/usr/bin/env python3
"""Read actual Neo4j pilot counts; independent of official nodes.csv/edges.csv."""
import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--run-id",default="itunes-v2-pilot-001-private-catalog-all-002")
args=parser.parse_args()
load_dotenv(ROOT / ".env",override=False)
username=os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
if not all([os.getenv("NEO4J_URI"),username,os.getenv("NEO4J_PASSWORD")]):
    parser.exit(2,"Neo4j configuration missing\n")
try:
    with GraphDatabase.driver(os.environ["NEO4J_URI"],auth=(username,os.environ["NEO4J_PASSWORD"]),connection_timeout=8) as driver:
        driver.verify_connectivity()
        with driver.session(database=os.getenv("NEO4J_DATABASE") or "neo4j",default_access_mode="READ") as session:
            counts=dict(session.run("MATCH (n:VMGPreview {run_id:$run_id}) OPTIONAL MATCH (n)-[r {run_id:$run_id}]->() "
                                    "RETURN count(DISTINCT n) AS nodes,count(DISTINCT r) AS edges",run_id=args.run_id).single())
            other=[dict(row) for row in session.run("MATCH (n:VMGPreview) RETURN n.run_id AS run_id,count(n) AS nodes ORDER BY nodes DESC LIMIT 10")]
            relations=[dict(row) for row in session.run("MATCH (:VMGPreview {run_id:$run_id})-[r {run_id:$run_id}]->() "
                                                    "RETURN type(r) AS relation,count(r) AS edges ORDER BY edges DESC",run_id=args.run_id)]
    print(json.dumps({"database":os.getenv("NEO4J_DATABASE") or "neo4j","run_id":args.run_id,
                      **counts,"relations":relations,"available_preview_runs":other},ensure_ascii=False,indent=2))
except Exception as exc:
    parser.exit(2,f"Neo4j read failed: {type(exc).__name__}\n")
