#!/usr/bin/env python3
"""Read v4 checkpoint progress without taking its crawl lock or calling APIs."""
import argparse
import fcntl
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--run-id",default="v4-preview-001")
args=parser.parse_args()
if Path(args.run_id).name!=args.run_id:
    parser.exit(2,"Invalid run ID\n")
run=ROOT / "data/runs" / args.run_id
path=run / "state.json"
if not path.exists():
    parser.exit(2,"No checkpoint yet for this run\n")
state=json.loads(path.read_text())
lock_path=run / ".lock"
active=False
with lock_path.open("a") as lock:
    try:fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:active=True
    else:fcntl.flock(lock,fcntl.LOCK_UN)
metrics=run / "metrics.json"
receipt=run / "import_receipt.json"
print(json.dumps({
    "run_id":args.run_id,"active":active,"saved_at":state.get("saved_at"),
    "checkpoint_age_seconds":round((datetime.now(timezone.utc)-datetime.fromisoformat(state["saved_at"])).total_seconds()),
    "nodes":len(state["nodes"]),"node_limit":state["max_nodes"],"remaining_nodes":state["max_nodes"]-len(state["nodes"]),
    "edges":len(state["edges"]),"api_calls":state["api_calls"],
    "visited_artists":len(state["visited_artist_ids"]),"queued_artists":len(state["queued_artist_ids"]),
    "pending_feature_names":len(state["pending_names"]),"review_queue":len(state["review_queue"]),
    "final_metrics_written":metrics.exists(),"neo4j_import_receipt_written":receipt.exists(),
    "stop_reason":json.loads(metrics.read_text()).get("status") if metrics.exists() else None,
    "neo4j_run_id":json.loads(receipt.read_text()).get("run_id") if receipt.exists() else None,
},ensure_ascii=False,indent=2))
