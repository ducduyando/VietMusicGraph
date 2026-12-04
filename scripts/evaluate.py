#!/usr/bin/env python3
"""Evaluate manual labels and regenerate the current iTunes pilot report."""
from _bootstrap import ROOT
import sys
sys.path.insert(0, str(ROOT))
from src.main import main
if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python scripts/evaluate.py <current-run-directory>")
    raise SystemExit(main(["--report", "--run-dir", sys.argv[1]]))
