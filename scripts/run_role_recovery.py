#!/usr/bin/env python3
"""Preserve v6.1 and recover only reviewed, recording-level Artist–Song roles."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv
from vietmusicgraph.bfs_v4 import atomic_json
from vietmusicgraph.preview_import import import_private_preview
from vietmusicgraph.role_recovery import RoleRecovery, load_seed_aliases

BASE = ROOT / "data/runs/v6.1-preview-001"
CONTEXT = ("checkpoint.json", "bfs_queue.csv", "discovery_paths.csv",
           "competition_discovery_paths.csv", "v5_discovery_paths.csv")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows, *, columns=None):
    rows = list(rows)
    names = columns or sorted({key for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=names)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
                             for key, value in row.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="v6.1-role-recovery-001")
    parser.add_argument("--credit-evidence", type=Path,
                        default=ROOT / "config/role_credit_evidence.csv")
    parser.add_argument("--preserve-catalog-layer", action="store_true",
                        help="Keep v6.1 catalog links in a separate private discovery layer")
    parser.add_argument("--import-neo4j", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", args.run_id):
        parser.error("Invalid run ID")
    load_dotenv(ROOT / ".env", override=False)
    baseline_files = ("preview.json", "metrics.json", "catalog_associations.csv",
                      "import_receipt.json", *CONTEXT)
    before = {name: digest(BASE / name) for name in baseline_files}
    baseline = json.loads((BASE / "preview.json").read_text(encoding="utf-8"))
    baseline_metrics = json.loads((BASE / "metrics.json").read_text(encoding="utf-8"))
    receipt = json.loads((BASE / "import_receipt.json").read_text(encoding="utf-8"))
    associations = csv_rows(BASE / "catalog_associations.csv")
    if (baseline_metrics.get("nodes"), baseline_metrics.get("semantic_edges"),
            baseline_metrics.get("catalog_associations")) != (
            len(baseline["nodes"]), len(baseline["edges"]), len(associations)):
        raise ValueError("v6.1 snapshot, metrics and association counts disagree")
    if (receipt.get("nodes"), receipt.get("edges"), receipt.get("catalog_associations")) != (
            len(baseline["nodes"]), len(baseline["edges"]), len(associations)):
        raise ValueError("v6.1 Neo4j receipt differs from disk snapshot")
    evidence = csv_rows(args.credit_evidence)
    pipeline = RoleRecovery(baseline, associations,
                            seed_aliases=load_seed_aliases(ROOT / "config/seed_artists.csv"),
                            run_id=args.run_id)
    pipeline.add_credit_evidence(evidence)
    preview = pipeline.preview(preserve_catalog_layer=args.preserve_catalog_layer)
    out = ROOT / "data/runs" / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    if (out / "import_receipt.json").exists() and (out / "preview.json").exists():
        prior = json.loads((out / "preview.json").read_text(encoding="utf-8"))
        if prior != preview:
            parser.error("Imported run is immutable; choose a new run ID for different credits")
    metrics = pipeline.metrics(preserve_catalog_layer=args.preserve_catalog_layer)
    metrics.update({"baseline_paths": {name: str(BASE / name) for name in baseline_files},
                    "baseline_sha256": before,
                    "credit_evidence_rows_examined": len(evidence),
                    "api_calls_actual": 0,
                    "neo4j_import": {"status": "not_requested"},
                    "source_rights_status": "itunes_catalog_pending; reviewed_role_edges_require_permitted_rights"})
    atomic_json(out / "preview.json", preview)
    atomic_json(out / "metrics.json", metrics)
    write_csv(out / "unresolved_credits.csv", pipeline.unresolved_rows())
    write_csv(out / "accepted_role_credits.csv", pipeline.accepted_credits,
              columns=["source", "target", "relation", "role", "recording_id", "source_system",
                       "source_url", "source_record", "evidence", "confidence", "validation_status",
                       "storage_rights", "reviewed_by"])
    write_csv(out / "credit_evidence_review.csv", pipeline.evidence_review)
    if args.preserve_catalog_layer:
        shutil.copyfile(BASE / "catalog_associations.csv", out / "catalog_associations.csv")
    for name in CONTEXT:
        shutil.copyfile(BASE / name, out / name)
    after = {name: digest(BASE / name) for name in baseline_files}
    if after != before:
        raise RuntimeError("v6.1 baseline changed during role recovery")
    if args.import_neo4j:
        user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        if not all((os.getenv("NEO4J_URI"), user, os.getenv("NEO4J_PASSWORD"))):
            parser.error("Neo4j credentials missing; export completed without import")
        from neo4j import GraphDatabase
        from neo4j.exceptions import AuthError, ServiceUnavailable
        try:
            with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(user, os.environ["NEO4J_PASSWORD"]),
                                      connection_timeout=8) as driver:
                driver.verify_connectivity()
                import_result = import_private_preview(driver, preview,
                                                       database=os.getenv("NEO4J_DATABASE") or "neo4j")
        except (ServiceUnavailable, AuthError) as exc:
            reason = ("dns_before_authentication" if "DNS resolve" in str(exc)
                      else "authentication_failed" if isinstance(exc, AuthError)
                      else "neo4j_service_unavailable")
            metrics["neo4j_import"] = {"status": "not_imported", "reason": reason}
            atomic_json(out / "metrics.json", metrics)
            parser.exit(2, f"Role recovery export complete; Neo4j {reason}. No import claimed.\n")
        atomic_json(out / "import_receipt.json", import_result)
        metrics["neo4j_import"] = import_result
        atomic_json(out / "metrics.json", metrics)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
