#!/usr/bin/env python3
"""Add a custom Artist seed without any external source ID."""
import argparse
from uuid import uuid4
from _bootstrap import ROOT
from vietmusicgraph.graph import read_csv, write_csv
from vietmusicgraph.normalize import match_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--alias", action="append", default=[])
    parser.add_argument("--official-url", default="")
    parser.add_argument("--wikipedia-title", default="")
    parser.add_argument("--manual-review", action="store_true")
    parser.add_argument("--priority", type=int, default=100)
    args = parser.parse_args()
    if not args.name.strip():
        parser.error("Name is required")
    path = ROOT / "config/artists.csv"
    rows = read_csv(path)
    token = str(uuid4())
    ambiguous = args.manual_review or match_key(args.name) == match_key("Gió") or any(match_key(r["name"]) == match_key(args.name) for r in rows)
    row = {"local_id": "custom-" + token, "entity_id": "vmg:artist:" + token, "name": args.name.strip(),
           "aliases": "|".join(args.alias), "official_url": args.official_url, "priority": args.priority,
           "identity_status": "ambiguous" if ambiguous else "unresolved", "wikipedia_title": args.wikipedia_title}
    rows.append(row)
    write_csv(path, rows, list(row))
    print("Added custom seed", row["local_id"], "(no external identity asserted)")


if __name__ == "__main__":
    main()
