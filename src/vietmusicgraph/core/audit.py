"""Offline consistency checks for the recorded repository and dataset audit."""

from pathlib import Path

from .io import read_csv, read_json, sha256


def audit_checkout(root: Path) -> dict:
    manifests = root / "data/manifests"
    dataset = read_json(manifests / "dataset_manifest.json")
    baseline = read_json(manifests / "baseline_graph_manifest.json")
    reports = root / "reports/refactor"
    inventory = read_csv(reports / "file_inventory.csv")
    expected = {row["path"]: (row["decision"], row["destination"]) for row in inventory}
    for filename in ("retention_decisions.csv", "migration_map.csv"):
        rows = read_csv(reports / filename)
        if (
            len(rows) != len(inventory)
            or {row["old_path"]: (row["decision"], row["destination"]) for row in rows} != expected
        ):
            raise ValueError("Inventory is inconsistent with the retention or migration map")
    verified = 0
    for collection in dataset["datasets"]:
        for entry in collection["files"]:
            path = (root / entry["path"]).resolve()
            if not path.is_relative_to(root.resolve()) or sha256(path) != entry["sha256"]:
                raise ValueError(f"Registry checksum changed: {entry['path']}")
            verified += 1
    candidate = root / baseline["expected_local_path"]
    return {
        "audited_legacy_paths": len(inventory),
        "verified_registry_files": verified,
        "provisional_run": baseline["id"],
        "snapshot_available": candidate.is_file(),
    }
