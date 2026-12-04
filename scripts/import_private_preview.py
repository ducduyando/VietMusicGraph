#!/usr/bin/env python3
"""Import the reviewed Wxrdie profile's source-observed pilot into private Neo4j labels."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "src"))
from dotenv import load_dotenv
from vietmusicgraph.preview_server import build_preview, build_pilot_preview, PreviewUnavailable
from vietmusicgraph.preview_import import import_private_preview

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--run-id",required=True,help="Fresh pilot run with unexpired source cache")
parser.add_argument("--artist-id",default="1452734309")
parser.add_argument("--all-seeds",action="store_true",help="Import selected profiles for all pilot seeds as unreviewed candidates")
args=parser.parse_args()
try:
    if Path(args.run_id).name != args.run_id:
        raise ValueError("Invalid run ID")
    load_dotenv(ROOT / ".env",override=False)
    preview=(build_pilot_preview(ROOT,ROOT / "data/runs" / args.run_id) if args.all_seeds else
             build_preview(ROOT,ROOT / "data/runs" / args.run_id,args.artist_id))
    from neo4j import GraphDatabase
    username=os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
    if not all([os.getenv("NEO4J_URI"),username,os.getenv("NEO4J_PASSWORD")]):
        raise ValueError("Neo4j credentials missing")
    with GraphDatabase.driver(os.environ["NEO4J_URI"],auth=(username,os.environ["NEO4J_PASSWORD"]),connection_timeout=8) as driver:
        driver.verify_connectivity()
        result=import_private_preview(driver,preview,database=os.getenv("NEO4J_DATABASE") or "neo4j")
    receipt=ROOT / "reports" / (result["run_id"] + "-import.json")
    receipt.parent.mkdir(parents=True,exist_ok=True)
    receipt.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))
except (PreviewUnavailable,ValueError,FileNotFoundError) as exc:
    parser.exit(2,f"Import stopped: {exc}\n")
except Exception as exc:
    parser.exit(2,f"Import stopped: {type(exc).__name__}; no success claimed.\n")
