#!/usr/bin/env python3
"""Bounded private BFS preview from the immutable Neo4j v2 snapshot."""
import argparse
import csv
import fcntl
import json
import os
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "src"))
from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import BFSExpansion, read_base, atomic_json, export_paths
from vietmusicgraph.itunes import ITunesAdapter
from vietmusicgraph.http import APIError
from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.usage import UsagePolicy

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--run-id",default="v4-preview-001")
parser.add_argument("--max-nodes",type=int,default=2200)
parser.add_argument("--max-api-calls",type=int,default=350)
parser.add_argument("--resume",action="store_true")
parser.add_argument("--dry-run",action="store_true",help="Read v2 base and report candidate count; no iTunes calls or import")
parser.add_argument("--import-neo4j",action="store_true",help="Import completed/paused private snapshot under a v4-only run ID")
args=parser.parse_args()
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}",args.run_id):
    parser.exit(2,"Invalid run ID\n")
load_dotenv(ROOT / ".env",override=False)
user=os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
if not all([os.getenv("NEO4J_URI"),user,os.getenv("NEO4J_PASSWORD")]):
    parser.exit(2,"Neo4j configuration missing\n")
out=ROOT / "data/runs" / args.run_id
out.mkdir(parents=True,exist_ok=True)
state_file=out / "state.json"
with (out / ".lock").open("a") as lock:
    try:fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:parser.exit(2,"This v4 run is already active\n")
    try:
        from neo4j import GraphDatabase
        with GraphDatabase.driver(os.environ["NEO4J_URI"],auth=(user,os.environ["NEO4J_PASSWORD"]),connection_timeout=8) as driver:
            driver.verify_connectivity()
            database=os.getenv("NEO4J_DATABASE") or "neo4j"
            with (ROOT / "config/artists.csv").open(newline="") as file:seeds=list(csv.DictReader(file))
            if state_file.exists():
                if not args.resume and not args.dry_run:
                    raise ValueError("Existing checkpoint; pass --resume or choose a new run ID")
                graph=BFSExpansion([],[],seeds,max_nodes=args.max_nodes,run_id=args.run_id,state=json.loads(state_file.read_text()))
            else:
                base_nodes,base_edges=read_base(driver,database)
                graph=BFSExpansion(base_nodes,base_edges,seeds,max_nodes=args.max_nodes,run_id=args.run_id)
            if args.dry_run:
                report=graph.report("dry_run_no_api_calls_no_import")
                print(json.dumps(report,ensure_ascii=False,indent=2));raise SystemExit(0)
            policy=UsagePolicy.load(ROOT / "config/source_rights.yaml")
            api=ITunesAdapter(cache_dir=ROOT / "data/discovery/itunes",checkpoint=out / "itunes_checkpoint.json",
                              policy=policy,request_budget=max(1,args.max_api_calls-graph.api_calls),ttl=3600,limit=50)
            stop="api_budget_reached"
            while graph.api_calls<args.max_api_calls:
                try:status=graph.step(api)
                except APIError as exc:
                    stop="api_budget_reached" if exc.category=="pilot_request_budget_exhausted" else "source_"+exc.category
                    atomic_json(state_file,graph.snapshot())
                    break
                atomic_json(state_file,graph.snapshot())
                if status!="progress":stop=status;break
            atomic_json(out / "metrics.json",graph.report(stop))
            export_paths(out / "discovery_paths.csv",graph.paths)
            with (out / "review_queue.csv").open("w",encoding="utf-8",newline="") as file:
                writer=csv.DictWriter(file,fieldnames=["name","song_id","depth","reason","candidate_count","source_url","path"],extrasaction="ignore")
                writer.writeheader()
                for row in graph.review_queue:writer.writerow({**row,"path":" → ".join(row.get("path",[]))})
            result=graph.report(stop)
            if args.import_neo4j and not stop.startswith("source_"):
                result["neo4j"]=import_private_preview(driver,graph.preview(),database=database)
                atomic_json(out / "import_receipt.json",result["neo4j"])
            print(json.dumps(result,ensure_ascii=False,indent=2))
    except ValueError as exc:
        parser.exit(2,f"v4 stopped: {exc}\n")
    except Exception as exc:
        # Driver exceptions can include URI or credentials. Keep output categorical.
        parser.exit(2,f"v4 stopped: {type(exc).__name__}; no successful import claimed. Check checkpoint in {out}.\n")
