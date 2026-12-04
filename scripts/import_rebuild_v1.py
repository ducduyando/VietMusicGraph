#!/usr/bin/env python3
"""Explicit private import of fresh rebuild; never modifies earlier runs."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv
from vietmusicgraph.rebuild_import import import_rebuild


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="vmg-rebuild-v1-001")
    args = parser.parse_args()
    if Path(args.run_id).name != args.run_id:
        parser.error("Invalid run ID")
    load_dotenv(ROOT / ".env", override=False)
    user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
    if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
        parser.error("Neo4j credentials missing")
    preview = json.loads((ROOT / "data/runs" / args.run_id / "preview.json").read_text(encoding="utf-8"))
    from neo4j import GraphDatabase
    try:
        with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                                  connection_timeout=8) as driver:
            driver.verify_connectivity()
            receipt = import_rebuild(driver, preview, database=os.getenv("NEO4J_DATABASE") or "neo4j")
    except Exception as exc:
        parser.exit(2, f"Import not completed: {type(exc).__name__}.\n")
    out = ROOT / "data/runs" / args.run_id / "import_receipt.json"
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
