"""Test a registered local 4.2B candidate on validation before any test scoring."""

import argparse
from collections import Counter
import json
from pathlib import Path

import yaml

from continue_career_extraction import contextual_ner, hybrid_ner, load_ner, metrics, multilabel, records
from evaluate_career_gold import load_rows
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings

TAG = "qwen3.5:4b"
REVISION = "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"


def run(args):
    output = args.output
    protocol = read_json(output / "protocol.json")
    prior = read_json(output / "selection_lock.json")
    if sha256(args.test) != prior["test_sha256"]:
        raise ValueError("Independent reference differs from the first candidate's locked test")
    validation = {
        k: r for k, r in load_rows(args.development).items() if k in protocol["relation_validation_ids"]
    }
    cached = load_rows(args.cached)
    dictionary = Dictionary(read_json(args.catalogue))
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    config = yaml.safe_load(Path("configs/corpus_model.yaml").read_text(encoding="utf8"))
    config.update(context_tokens=4096, generation_tokens=1100, timeout_seconds=150, disable_thinking=[TAG])
    model = inference_settings(Path.cwd(), TAG, output / "model4_cache", config)
    if model.metadata["revision"] != REVISION or model.metadata["parameters"] > 9_000_000_000:
        raise ValueError("Unapproved model identity")
    ner = contextual_ner if prior["ner_el"] == "contextual_ner" else hybrid_ner
    counts = Counter()
    validation_preds = {}
    for sid, row in validation.items():
        entities = json.loads(cached[sid]["entities_json"])
        _, verified = multilabel(model, ner(row["text"], entities, dictionary), counts)
        validation_preds[sid] = verified.row()
        print("4B validation", len(validation_preds), "/", len(validation), flush=True)
    val = metrics(validation, validation_preds, schema)
    candidate = val["RE"]["micro"]["f1"]
    previous = max(prior["validation_re_f1"].values())
    promoted = candidate > previous
    decision = {
        "candidate": TAG,
        "revision": REVISION,
        "candidate_validation_f1": candidate,
        "previous_validation_f1": previous,
        "selected_for_test": promoted,
        "test_sha256": prior["test_sha256"],
        "selection_rule": "strictly greater RE validation F1",
        "code_sha256": sha256(Path(__file__)),
    }
    atomic_json(output / "model4_selection_lock.json", decision)
    result = list(records("validation", "model4_two_stage_verified", val, ("RE",)))
    if promoted:
        test = load_rows(args.test)
        predictions = {}
        for sid, row in test.items():
            entries = load_ner(row, model, schema, counts)
            _, verified = multilabel(model, ner(row["text"], entries, dictionary), counts)
            predictions[sid] = verified.row()
            print("4B test", len(predictions), "/", len(test), flush=True)
        result.extend(
            records(
                "independent_test",
                "model4_two_stage_verified",
                metrics(test, predictions, schema),
                ("NER", "EL", "RE"),
            )
        )
        atomic_json(output / "private_model4_predictions.json", predictions)
    write_table(output / "model4_metrics.csv", result)
    atomic_json(
        output / "model4_audit.json",
        {"model": model.metadata, "options": model.options, "counts": dict(counts)},
    )
    print(json.dumps(decision), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "test", "development", "cached", "catalogue"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())
