#!/usr/bin/env python3
"""Import the current pilot only after quality and rights validation."""
import argparse
import sys
from _bootstrap import ROOT, setup
sys.path.insert(0, str(ROOT))
from src.main import main
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        setup()
        from vietmusicgraph.graph import load_graph
        from vietmusicgraph.usage import UsagePolicy
        from vietmusicgraph.validation import validate_verified_kg
        import json
        print(json.dumps({**validate_verified_kg(load_graph(args.run_dir), UsagePolicy.load(ROOT / "config/source_rights.yaml")), "status":"CSV_validated_only_not_imported"}))
    else:
        raise SystemExit(main(["--import-neo4j", "--run-dir", args.run_dir]))
