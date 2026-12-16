"""Collect only aggregate tables from the corrected Atlas experiment runs."""

import argparse
from collections import Counter
from csv import DictReader
from hashlib import sha256 as hash_bytes
from pathlib import Path
from shutil import copyfile

from final_career_qa import summarize
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table


def compare_historical(qa_identity, output):
    historical = Path(__file__).resolve().parents[1] / "reports/research_execution/final_knowledge_graph"
    manifest = read_json(historical / "qa_run_manifest.json")
    for prior, current in (
        ("question_sha256", "questions_sha256"),
        ("config_sha256", "config_sha256"),
        ("prompt_file_sha256", "prompt_sha256"),
    ):
        if manifest[prior] != qa_identity[current]:
            raise ValueError(f"Historical QA comparison mismatch: {prior}")
    if manifest["model"]["revision"] != qa_identity["model"]["revision"]:
        raise ValueError("Historical QA used a different model revision")

    def read_metrics(path):
        with path.open(encoding="utf-8", newline="") as stream:
            return {row["method"]: row for row in DictReader(stream)}

    official = {
        **read_metrics(historical / "qa_method_comparison.csv"),
        **read_metrics(historical / "qa_ablation_results.csv"),
    }
    candidate = read_metrics(output / "model_metrics.csv")
    rows = []
    for method, row in candidate.items():
        prior = official[method]
        if row["n"] != prior["n"]:
            raise ValueError(f"QA question counts differ for {method}")
        a, b = float(prior["f1"]), float(row["f1"])
        rows.append(
            {
                "method": method,
                "questions": int(row["n"]),
                "official_f1": a,
                "candidate_f1": b,
                "delta_percentage_points": 100 * (b - a),
            }
        )
    write_table(output / "qa_historical_comparison.csv", rows)


def collect(qa, sna, output):
    deterministic = read_json(qa / "deterministic_progress.json")
    model = read_json(qa / "model_progress.json")
    identity = model["identity"]
    for field in ("candidate_sha256", "questions_sha256", "config_sha256", "prompt_sha256"):
        if identity[field] != deterministic["identity"][field]:
            raise ValueError(f"QA checkpoints disagree on {field}")
    target = len(deterministic["scores"])
    for file in ("deterministic_metrics.csv", "deterministic_by_hop.csv"):
        copyfile(qa / file, output / file)
    methods = identity["methods"]
    measurements = model["scores"]
    counts = Counter(row["method"] for row in measurements.values())
    matched = [
        measurements[f"{i}:{m}"]
        for i in range(target)
        if all(f"{i}:{m}" in measurements for m in methods)
        for m in methods
    ]
    write_table(
        output / "model_completion.csv",
        [{"method": m, "completed_questions": counts[m], "target_questions": target} for m in methods],
    )
    if (qa / "model_metrics.csv").is_file() and all(counts[m] == target for m in methods):
        for file in ("model_metrics.csv", "model_by_hop.csv"):
            copyfile(qa / file, output / file)
        compare_historical(identity, output)
        (output / "model_interim_matched.csv").unlink(missing_ok=True)
    elif matched:
        write_table(output / "model_interim_matched.csv", summarize(matched, ("method",)))
    manifest = sna / "run_manifest.json"
    sna_identity = None
    if manifest.is_file():
        recorded = read_json(manifest)
        sna_identity = recorded["identity"]
        if sna_identity["snapshots"]["G2"]["sha256"] != identity["candidate_sha256"]:
            raise ValueError("SNA and QA used different candidate graphs")
        for stem in (
            "topology",
            "small_world",
            "null_replicates",
            "community_trials",
            "community_stability",
            "coreness",
            "sensitivity",
            "community_distribution",
        ):
            file = stem + ".csv"
            if sha256(sna / file) != recorded["outputs"][file]:
                raise ValueError(f"SNA output checksum mismatch: {file}")
            copyfile(sna / file, output / ("full_topology.csv" if stem == "topology" else file))
    atomic_json(
        output / "experiment_manifest.json",
        {
            "run_id": "atlas-recording-credit-correction",
            "qa_identity": identity,
            "deterministic_question_count": target,
            "model_matched_question_count": len(matched) // len(methods),
            "sna_identity": sna_identity,
            "table_sha256_lf": {
                file.name: hash_bytes(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                for file in sorted(output.glob("*.csv"))
            },
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("qa", "sna", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    collect(args.qa, args.sna, args.output)
