"""Score extraction pipelines on the document-split benchmark.

Development uses the existing 100-passage reference. Validation and test use the locked
references from `build_extraction_benchmark.py` and `compile_extraction_reference.py`.
Production baselines are rebuilt from the frozen topic-inference cache without new inference.
The test split is scored only with `--test`, which requires a selection lock written from
validation results.
"""

import argparse
import csv
import json
from pathlib import Path

import yaml

from compare_career_ai import Predictions, apply_rules, apply_slm, apply_validated, cached_response
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.career_extraction import CareerExtractor
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_scoring import flatten, oracle_rows, score

TOPIC = Path("E:/VietMusicGraph-topic/results")
HISTORY = TOPIC / "career-relations-expanded-history"
INFERENCE = HISTORY / "topic_inference"
CATALOGUE = HISTORY / "snapshots/G2/preview.json"


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["sample_id"]: row for row in csv.DictReader(handle)}


def load_windows():
    windows = {}
    for line in (HISTORY / "topic_extraction_windows.jsonl").read_text(encoding="utf8").splitlines():
        window = json.loads(line)
        windows[window["chunk_id"]] = window
    return windows


def development_split(windows):
    reference = read_rows(TOPIC / "career-ai-evaluation/codex_reference.csv")
    samples = read_rows(TOPIC / "career-gold-annotation/ner_re_annotation.csv")
    by_position = {(w["document_id"], w["start"]): w for w in windows.values()}
    rows, sample_windows = {}, {}
    for sid, row in reference.items():
        source = samples[sid]
        window = by_position[source["document_id"], int(source["offset_in_document"])]
        if window["text"] != row["text"]:
            raise ValueError(f"{sid}: frozen text mismatch")
        rows[sid] = row
        sample_windows[sid] = window
    return rows, sample_windows


def benchmark_split(run, split, windows):
    path = run / "benchmark" / f"{split}_reference.csv"
    lock = read_json(path.with_suffix(".lock.json"))
    if sha256(path) != lock["reference_sha256"]:
        raise ValueError(f"{split} reference changed after locking")
    rows = read_rows(path)
    return rows, {sid: windows[sid] for sid in rows}


def production_arms(rows, sample_windows, dictionary, schema, *, inference=INFERENCE):
    preview = read_json(CATALOGUE)
    names = {node["id"]: node["name"] for node in preview["nodes"]}
    identity = read_json(inference / "identity.json")
    caches = [inference / "responses", TOPIC / "career-relations-expanded/topic_inference/responses"]
    arms = {name: {} for name in ("production_rules", "production_slm", "production_hybrid")}
    for sid in rows:
        window = sample_windows[sid]
        name = window["chunk_id"] + ".json"
        retry = inference / "retries" / name
        state = read_json(retry if retry.is_file() else inference / "windows" / name)
        payload = (
            cached_response(window, names, identity, caches, state) if state["status"] == "returned" else None
        )
        rule, slm, hybrid = (Predictions(window["text"], dictionary) for _ in range(3))
        apply_rules(rule, dictionary)
        if payload is not None:
            apply_slm(slm, payload, schema)
        hybrid.entities, hybrid.links, hybrid.relations = (
            dict(rule.entities),
            dict(rule.links),
            set(rule.relations),
        )
        apply_validated(hybrid, window, state, dictionary, schema)
        for arm, prediction in zip(arms, (rule, slm, hybrid), strict=True):
            arms[arm][sid] = prediction.row()
    return arms


def candidate_arms(rows, sample_windows, extractor, production):
    arms = {"typed_hybrid_rules": {}, "typed_hybrid_rules_oracle": {}}
    oracle = oracle_rows(rows)
    for sid, row in rows.items():
        window = sample_windows[sid]
        slm_entities = json.loads(production["production_slm"][sid]["entities_json"])
        arms["typed_hybrid_rules"][sid] = extractor.extract(window, slm_entities).row()
        arms["typed_hybrid_rules_oracle"][sid] = extractor.relations_for(window, oracle[sid]).row()
    return arms


def evaluate_split(split, rows, sample_windows, dictionary, schema, extractor):
    production = production_arms(rows, sample_windows, dictionary, schema)
    arms = {**production, **candidate_arms(rows, sample_windows, extractor, production)}
    results, records = {}, []
    for arm, predictions in arms.items():
        result = score(rows, predictions, schema["entities"])
        results[arm] = result
        records.extend(flatten(result, split, arm))
    return arms, results, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--splits", nargs="+", default=["development", "validation"])
    parser.add_argument("--label", default="iteration")
    args = parser.parse_args()
    if "test" in args.splits and not (args.run / "selection_lock.json").is_file():
        raise SystemExit("Test scoring requires a selection lock from validation")
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    dictionary = Dictionary(read_json(CATALOGUE))
    windows = load_windows()
    development, development_windows = development_split(windows)
    extractor = CareerExtractor(dictionary, development)
    output = args.run / "iterations" / args.label
    output.mkdir(parents=True, exist_ok=True)
    all_records = []
    for split in args.splits:
        if split == "development":
            rows, sample_windows = development, development_windows
        else:
            rows, sample_windows = benchmark_split(args.run, split, windows)
        arms, results, records = evaluate_split(split, rows, sample_windows, dictionary, schema, extractor)
        all_records.extend(records)
        atomic_json(output / f"{split}_predictions.json", arms)
        for arm, result in results.items():
            micro = {
                t: round(result[t]["micro"]["f1"] * 100, 2) for t in ("NER", "EL", "RE_MENTION", "RE_ENTITY")
            }
            print(split, arm, micro, flush=True)
    write_table(output / "metrics.csv", all_records)
    atomic_json(
        output / "identity.json",
        {
            "label": args.label,
            "splits": args.splits,
            "code_sha256": sha256(Path(__file__)),
            "extractor_sha256": sha256(Path("src/vietmusicgraph/enrichment/career_extraction.py")),
        },
    )


if __name__ == "__main__":
    main()
