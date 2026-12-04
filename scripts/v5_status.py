#!/usr/bin/env python3
"""Inspect a v5 checkpoint without API calls or changing the crawl."""
import argparse
import fcntl
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--run-id", default="v5-preview-001")
args = parser.parse_args()
if Path(args.run_id).name != args.run_id:
    parser.exit(2, "Invalid run ID\n")
run = ROOT / "data/runs" / args.run_id
state_path = run / "state.json"
if not state_path.exists():
    parser.exit(2, "No v5 checkpoint yet\n")
state = json.loads(state_path.read_text(encoding="utf-8"))
with (run / ".lock").open("a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        active = False
    except BlockingIOError:
        active = True
metrics = run / "metrics.json"
receipt = run / "import_receipt.json"
print(json.dumps({
    "run_id": args.run_id, "active": active,
    "saved_at": state.get("saved_at"),
    "checkpoint_age_seconds": round((datetime.now(timezone.utc) - datetime.fromisoformat(state["saved_at"])).total_seconds()),
    "nodes": len(state["nodes"]), "max_nodes": state["max_nodes"],
    "edges": len(state["edges"]), "api_calls": state["api_calls"],
    "completed_artists": len(state["visited_artist_ids"]),
    "queued_artists": len(state["frontier"]),
    "pending_names": len(state["pending_names"]),
    "carryover_reused": len(state.get("carryover_reused", [])),
    "stop_reason": json.loads(metrics.read_text()).get("status") if metrics.exists() else None,
    "neo4j_run_id": json.loads(receipt.read_text()).get("run_id") if receipt.exists() else None,
}, ensure_ascii=False, indent=2))
