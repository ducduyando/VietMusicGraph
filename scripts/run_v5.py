#!/usr/bin/env python3
"""Artist-first v5 preview from the accepted v2 base; never mutates v2/v4."""
import argparse
import csv
import fcntl
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import read_base, atomic_json, export_paths
from vietmusicgraph.bfs_v5 import ArtistFirstBFS, local_v2_base
from vietmusicgraph.itunes import ITunesAdapter
from vietmusicgraph.http import APIError
from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.usage import UsagePolicy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v5-preview-001")
    parser.add_argument("--max-nodes", type=int, default=2200)
    parser.add_argument("--max-api-calls", type=int, default=350)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Use local v2 snapshot and v4 candidate cache; no API or Neo4j")
    parser.add_argument("--import-neo4j", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", args.run_id):
        parser.exit(2, "Invalid run ID\n")
    if args.max_api_calls < 1:
        parser.exit(2, "max-api-calls must be positive\n")
    if args.dry_run and args.import_neo4j:
        parser.exit(2, "Dry run cannot import Neo4j\n")
    out = ROOT / "data/runs" / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    state_file = out / "state.json"
    v4_state = ROOT / "data/runs/v4-preview-001/state.json"
    load_dotenv(ROOT / ".env", override=False)
    with (out / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(2, "This v5 run is already active\n")
        try:
            with (ROOT / "config/artists.csv").open(newline="", encoding="utf-8") as file:
                seeds = list(csv.DictReader(file))
            carryover = json.loads(v4_state.read_text(encoding="utf-8")).get("pending_names", []) if v4_state.exists() else []
            driver = None
            if args.dry_run:
                base_nodes, base_edges = local_v2_base(v4_state)
            else:
                user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
                if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
                    raise ValueError("Neo4j configuration missing")
                from neo4j import GraphDatabase
                driver = GraphDatabase.driver(os.environ["NEO4J_URI"],
                                              auth=(user, os.environ["NEO4J_PASSWORD"]),
                                              connection_timeout=8)
                driver.verify_connectivity()
                base_nodes, base_edges = read_base(driver, os.getenv("NEO4J_DATABASE") or "neo4j")
            if state_file.exists():
                if not args.resume and not args.dry_run:
                    raise ValueError("Existing v5 checkpoint; use --resume or a new run ID")
                graph = ArtistFirstBFS([], [], seeds, max_nodes=args.max_nodes,
                                       run_id=args.run_id, state=json.loads(state_file.read_text(encoding="utf-8")))
            else:
                graph = ArtistFirstBFS(base_nodes, base_edges, seeds,
                                       max_nodes=args.max_nodes, run_id=args.run_id, carryover=carryover)
            if args.dry_run:
                print(json.dumps(graph.report("offline_cache_dry_run_no_api_no_import"), ensure_ascii=False, indent=2))
                return 0
            policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
            api = ITunesAdapter(cache_dir=ROOT / "data/discovery/itunes",
                                checkpoint=out / "itunes_checkpoint.json", policy=policy,
                                request_budget=max(1, args.max_api_calls - graph.api_calls),
                                ttl=3600, limit=50)
            stop = "api_budget_reached"
            previous_print = -1
            while graph.api_calls < args.max_api_calls:
                try:
                    status = graph.step(api)
                except APIError as exc:
                    stop = "api_budget_reached" if exc.category == "pilot_request_budget_exhausted" else "source_" + exc.category
                    atomic_json(state_file, graph.snapshot())
                    break
                atomic_json(state_file, graph.snapshot())
                if graph.api_calls // 5 > previous_print:
                    previous_print = graph.api_calls // 5
                    print(f"v5 progress: api_calls={graph.api_calls} nodes={len(graph.nodes)} "
                          f"edges={len(graph.edges)} queued={len(graph.frontier)} "
                          f"pending_names={len(graph.pending_names)}", flush=True)
                if status != "progress":
                    stop = status
                    break
            result = graph.report(stop)
            atomic_json(out / "metrics.json", result)
            export_paths(out / "discovery_paths.csv", graph.paths)
            with (out / "review_queue.csv").open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=["name", "song_id", "source_artist_id", "depth", "reason", "source_url", "path"], extrasaction="ignore")
                writer.writeheader()
                for row in graph.review_queue:
                    writer.writerow({**row, "path": " → ".join(row.get("path", []))})
            if args.import_neo4j and not stop.startswith("source_"):
                result["neo4j"] = import_private_preview(driver, graph.preview(),
                                                          database=os.getenv("NEO4J_DATABASE") or "neo4j")
                atomic_json(out / "import_receipt.json", result["neo4j"])
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except ValueError as exc:
            parser.exit(2, f"v5 stopped: {exc}\n")
        except Exception as exc:
            parser.exit(2, f"v5 stopped: {type(exc).__name__}; no successful import claimed. Check {out}.\n")
        finally:
            if "driver" in locals() and driver is not None:
                driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
