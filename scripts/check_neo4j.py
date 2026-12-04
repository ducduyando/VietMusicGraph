#!/usr/bin/env python3
"""Check .env Neo4j configuration, transport, authentication and a read query."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dotenv import load_dotenv
from vietmusicgraph.neo4j_diagnostics import check_neo4j

if __name__ == "__main__":
    load_dotenv(ROOT / ".env", override=False)
    result = check_neo4j(os.environ)
    path = ROOT / "reports/neo4j-connectivity.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "connected_read_query_verified" else 2)
