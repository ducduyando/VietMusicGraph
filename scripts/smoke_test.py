#!/usr/bin/env python3
"""Compatibility launcher for the current iTunes pilot."""
import argparse
from _bootstrap import ROOT
import sys
sys.path.insert(0, str(ROOT))
from src.main import main
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["live"], default="live")
    parser.add_argument("--run-id", default="itunes-wiki-pilot-001")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    raise SystemExit(main(["--pilot", "--run-id", args.run_id] + (["--resume"] if args.resume else [])))
