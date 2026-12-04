"""View a real pilot's unexpired catalog graph on localhost without a DB import."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vietmusicgraph.preview_server import serve, write_temporary_snapshot
import json

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--run-id", default="itunes-local-002")
parser.add_argument("--artist-id", default="1452734309")
parser.add_argument("--port", type=int, default=8765)
parser.add_argument("--snapshot", action="store_true", help="Write an expiring HTML preview in the temporary discovery cache")
args = parser.parse_args()
try:
    if Path(args.run_id).name != args.run_id:
        raise ValueError("run-id must be a directory name")
    if args.snapshot:
        path, graph = write_temporary_snapshot(ROOT, ROOT / "data/runs" / args.run_id, args.artist_id)
        print(json.dumps({"preview": str(path), "expires_at": graph["expires_at"], **graph["metrics"]}, indent=2))
    else:
        serve(ROOT, ROOT / "data/runs" / args.run_id, args.artist_id, args.port)
except (ValueError, FileNotFoundError, OSError) as exc:
    parser.exit(2, f"Preview unavailable: {exc}\n")
