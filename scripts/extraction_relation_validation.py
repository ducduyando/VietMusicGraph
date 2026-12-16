"""Fit a small supervised relation classifier with directed, schema-filtered pairs."""

import argparse
from collections import Counter
from hashlib import sha256 as text_sha256
import json
from pathlib import Path
import re

import joblib
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
import yaml

from final_pair_acceptance import pair_candidates
from run_extraction_improvement import benchmark_split, development_split, load_windows
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.extraction_scoring import flatten, score

TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)
NO = "NO_RELATION"
SYMMETRIC = {"PERFORMED_WITH"}


def normalize_pair(left, right):
    return sorted((left, right), key=lambda e: (e["start"], e["end"], e["id"]))


def features(text, a, b):
    a, b = normalize_pair(a, b)
    blocks = {
        "left": text[max(0, a["start"] - 85) : a["start"]],
        "between": text[a["end"] : b["start"]],
        "right": text[b["end"] : b["end"] + 85],
    }
    result = {
        "first_type": a["type"],
        "second_type": b["type"],
        "gap": min(600, b["start"] - a["end"]) / 100,
        "sentences_between": min(8, len(re.findall(r"[.!?](?:\s|$)", blocks["between"]))),
    }
    for label, block in blocks.items():
        words = TOKEN.findall(block.casefold())
        result.update({f"{label}/{w}": 1 for w in words})
        result.update({f"{label}/{x} {y}": 1 for x, y in zip(words, words[1:])})
    return result


def examples(row):
    entities = sorted(json.loads(row["entities_json"]), key=lambda e: (e["start"], e["end"], e["id"]))
    by_id = {e["id"]: e for e in entities}
    annotated = {}
    for r in json.loads(row["relations_json"]):
        a, b = normalize_pair(by_id[r["source"]], by_id[r["target"]])
        forward = r["source"] == a["id"] or r["type"] in SYMMETRIC
        annotated[a["id"], b["id"]] = ("F_" if forward else "R_") + r["type"]
    for a, b, options in pair_candidates(entities):
        if b["start"] - a["end"] > 600 or not a["text"] or a["text"].casefold() == b["text"].casefold():
            continue
        label = annotated.get((a["id"], b["id"]), NO)
        if label not in options:
            continue
        yield a, b, options, label


def infer(row, text, model, cutoff, union, detector=None):
    pairs = list(examples({**row, "relations_json": "[]"}))
    relations = (
        {(r["type"], r["source"], r["target"]) for r in json.loads(row["relations_json"])} if union else set()
    )
    if pairs:
        matrix = [features(text, a, b) for a, b, _, _ in pairs]
        scores = model.predict_proba(matrix)
        if detector is not None:
            existence = detector.predict_proba(matrix)[:, 1]
            scores *= existence[:, None]
        classes = model.classes_
        for (a, b, options, _), probabilities in zip(pairs, scores, strict=True):
            probability, label = max(
                ((p, c) for p, c in zip(probabilities, classes, strict=True) if c in options),
                default=(0.0, NO),
            )
            if label == NO or probability < cutoff:
                continue
            direction, kind = label.split("_", 1)
            left, right = (a, b) if direction == "F" else (b, a)
            if kind in SYMMETRIC:
                left, right = sorted((left, right), key=lambda e: e["id"])
            relations.add((kind, left["id"], right["id"]))
    return {
        **row,
        "relations_json": json.dumps(
            [{"type": k, "source": a, "target": b} for k, a, b in sorted(relations)]
        ),
    }


def supported_training_pairs(path, windows, development_docs):
    for record in read_json(path):
        window = windows[record["chunk_id"]]
        text = window["text"]
        if (
            window["document_id"] != record["document_id"]
            or window["document_id"] not in development_docs
            or window["source_url"] != record["source_url"]
            or text_sha256(text.encode()).hexdigest() != record["text_sha256"]
        ):
            raise ValueError(f"Unverified development source: {record['chunk_id']}")
        for source, target in record["artist_pairs"]:
            if any(not 0 <= start < end <= len(text) for start, end in (source, target)):
                raise ValueError(f"Invalid span in {record['chunk_id']}")
            creator, beneficiary = [
                {"start": a, "end": b, "type": "Artist", "id": str(a)} for a, b in (source, target)
            ]
            direction = "F" if source < target else "R"
            yield features(text, creator, beneficiary), f"{direction}_WROTE_EXCLUSIVELY_FOR"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--exclusive-development", type=Path)
    parser.add_argument("--two-stage", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    windows = load_windows()
    dev, _ = development_split(windows)
    val, _ = benchmark_split(args.parent, "validation", windows)
    baseline = read_json(args.parent / "iterations/iter06/validation_predictions.json")["typed_hybrid_rules"]
    x, y = [], []
    for row in dev.values():
        for a, b, _, label in examples(row):
            x.append(features(row["text"], a, b))
            y.append(label)
    if args.exclusive_development:
        manifest = read_json(args.parent / "benchmark/split_manifest.json")
        reserved = set(manifest["split_documents"]["validation"]) | set(manifest["split_documents"]["test"])
        for feature_row, label in supported_training_pairs(
            args.exclusive_development, windows, set(manifest["development_documents"]) - reserved
        ):
            x.append(feature_row)
            y.append(label)
    model = make_pipeline(
        DictVectorizer(), LogisticRegression(max_iter=500, random_state=20261216, class_weight="balanced")
    )
    detector = None
    if args.two_stage:
        detector = make_pipeline(
            DictVectorizer(), LogisticRegression(max_iter=500, random_state=20261216, class_weight="balanced")
        )
        detector.fit(x, [label != NO for label in y])
        positives = [(features, label) for features, label in zip(x, y, strict=True) if label != NO]
        positive_features, positive_labels = zip(*positives, strict=True)
        model.fit(positive_features, positive_labels)
    else:
        model.fit(x, y)
    joblib.dump({"classifier": model, "detector": detector}, args.output / "local_relation_classifier.joblib")
    results = []
    for threshold in (0.2, 0.35, 0.55, 0.7, 0.85):
        for union in (False, True):
            label = f"supervised_relation_{'union' if union else 'replace'}_{threshold}"
            endpoint_sets = {
                "predicted_endpoints": baseline,
                "oracle_endpoints": {sid: {**row, "relations_json": "[]"} for sid, row in val.items()},
            }
            for endpoints, inputs in endpoint_sets.items():
                if union and endpoints == "oracle_endpoints":
                    continue
                predictions = {
                    sid: infer(inputs[sid], row["text"], model, threshold, union, detector)
                    for sid, row in val.items()
                }
                report = score(val, predictions, schema["entities"])
                arm = f"{label}_{endpoints}"
                results.extend(flatten(report, "validation", arm))
                print(arm, {k: round(report[k]["micro"]["f1"], 4) for k in ("RE_MENTION", "RE_ENTITY")})
    write_table(args.output / "validation_metrics.csv", results)
    atomic_json(
        args.output / "protocol.json",
        {
            "training_pairs": dict(Counter(y)),
            "test_scored": False,
            "two_stage": args.two_stage,
            "exclusive_development_sha256": sha256(args.exclusive_development)
            if args.exclusive_development
            else None,
            "parent_selection_sha256": sha256(args.parent / "selection_lock.json"),
            "runner_sha256": sha256(Path(__file__)),
            "seed": 20261216,
        },
    )


if __name__ == "__main__":
    main()
