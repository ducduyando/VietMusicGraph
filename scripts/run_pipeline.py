#!/usr/bin/env python3
"""Full-scale crawl stays disabled regardless of an editable decision field."""
import argparse
from _bootstrap import ROOT, setup
from vietmusicgraph.itunes_pipeline import refresh_report
if __name__ == "__main__":
    setup()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-run", required=True)
    args = parser.parse_args()
    metrics = refresh_report(ROOT, args.smoke_run)
    parser.exit(2, f"Pilot decision: {metrics['decision']}. Full-scale crawler is disabled; no crawl started.\n")
