"""VietMusicGraph current CLI: iTunes Search API + Wikipedia/Wikidata only."""
import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main(argv=None):
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from vietmusicgraph.itunes_pipeline import PIPELINE, configuration, diagnose, import_pilot, refresh_report, run_pilot, save_json
    from vietmusicgraph.itunes import ITunesAdapter
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ["diagnose", "pilot", "report", "import-neo4j"]:
        group.add_argument("--" + action, action="store_true")
    parser.add_argument("--run-id")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--seed-file", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    try:
        cfg, policy = configuration(ROOT)
        ITunesAdapter(cache_dir=ROOT / "data/discovery/itunes", policy=policy, ttl=cfg["discovery_ttl"]).purge_expired()
        if args.diagnose:
            result = diagnose(ROOT)
            path = ROOT / "reports" / ("itunes-diagnostics-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
            save_json(path, result)
            print(json.dumps({"report": str(path), **result}, ensure_ascii=False, indent=2))
            return 0 if all(r["http_status"] == 200 for r in result["targets"].values()) else 2
        if args.pilot:
            output, metrics = run_pilot(ROOT, run_id=args.run_id or "itunes-wiki-pilot-001", resume=args.resume, seed_file=args.seed_file)
            print(json.dumps({"output": str(output), "decision": metrics["decision"], "verified_nodes": metrics["total_nodes"],
                              "edges": metrics["total_edges"], "artist_match_rate": metrics["artist_match_rate"],
                              "catalog_preview_resources": metrics["catalog_preview"]["total_catalog_resources"] if metrics.get("catalog_preview") else None,
                              "catalog_relation_candidates": metrics["catalog_preview"]["total_relation_candidates"] if metrics.get("catalog_preview") else None,
                              "selected_profile_seeds": metrics["selected_live_profile_seed_count"],
                              "manual_precision": metrics["manual_precision"]["precision"]}, ensure_ascii=False, indent=2))
            return 0 if metrics["decision"] == "GO" else 2
        output = args.run_dir or (ROOT / "data/runs" / args.run_id if args.run_id else None)
        if output is None:
            runs = [p.parent for p in (ROOT / "data/runs").glob("*/run_manifest.json") if json.loads(p.read_text()).get("pipeline") == PIPELINE]
            if not runs:
                raise ValueError("No current pilot run exists")
            output = max(runs, key=lambda p: p.stat().st_mtime)
        result = import_pilot(ROOT, output) if args.import_neo4j else refresh_report(ROOT, output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if args.import_neo4j or result.get("decision") == "GO" else 2
    except FileExistsError:
        parser.exit(1, "Run already exists. Use --resume for unchanged config and unreviewed runs, or choose a new --run-id.\n")
    except Exception as exc:
        # Driver/request exceptions can contain secrets. Print only their class,
        # except local validation messages that do not include environment values.
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        parser.exit(2, f"STOP: {message}. No successful crawl/import is claimed.\n")


if __name__ == "__main__":
    raise SystemExit(main())
