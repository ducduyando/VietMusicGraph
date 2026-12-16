"""Validation-only supervised span reranking and historical generalization diagnostics."""

import argparse
from collections import Counter
from difflib import get_close_matches
import json
from pathlib import Path
import re

import yaml
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from run_extraction_improvement import (
    CATALOGUE,
    benchmark_split,
    development_split,
    load_windows,
)
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.career_extraction import CareerExtractor, Extraction
from vietmusicgraph.enrichment.music_extraction import Dictionary, key
from vietmusicgraph.evaluation.extraction_scoring import flatten, score

FOCUS = {"Artist", "Song"}
ARMS = ("typed_hybrid_rules", "production_slm", "production_rules")
TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def spans(row):
    return {(e["start"], e["end"], e["type"]) for e in json.loads(row["entities_json"])}


def span_features(text, span, origins):
    a, b, kind = span
    value = text[a:b]
    words = [w.casefold() for w in TOKEN.findall(value)]
    left = TOKEN.findall(text[max(0, a - 45) : a])[-4:]
    right = TOKEN.findall(text[b : b + 45])[:4]
    return {
        "kind": kind,
        "candidate_sources": "|".join(sorted(origins)),
        "token_count": min(len(words), 10),
        "length": min(len(value), 100),
        "starts_upper": bool(value and value[0].isupper()),
        "all_upper": value.isupper(),
        "surface_prefix": value[:3].casefold(),
        "surface_suffix": value[-3:].casefold(),
        "left_quote": text[max(0, a - 2) : a].strip() in {'"', "“", "«"},
        "right_quote": text[b : b + 2].strip() in {'"', "”", "»"},
        **{f"left_{i}": w.casefold() for i, w in enumerate(reversed(left))},
        **{f"right_{i}": w.casefold() for i, w in enumerate(right)},
    }


def candidates(predictions, sid):
    found = {}
    for arm in ARMS:
        for candidate in spans(predictions[arm][sid]):
            if candidate[2] in FOCUS:
                found.setdefault(candidate, set()).add(arm)
    return found


def rerank(window, baseline, found, probabilities, cutoff, extractor):
    accepted = sorted(spans(baseline) - {s for s in spans(baseline) if s[2] in FOCUS})
    for probability, incoming in sorted(zip(probabilities, found, strict=True), reverse=True):
        a, b, kind = incoming
        if probability < cutoff:
            continue
        if not any(a < end and start < b for start, end, _ in accepted):
            accepted.append((a, b, kind))
    extraction = Extraction(window["text"])
    for a, b, kind in sorted(accepted):
        extraction.mention(a, b, kind)
    extractor.link(extraction)
    return extractor.relations(extraction, window).row()


def linking_diagnostics(reference, dictionary, extractor):
    forms = {}
    for kind in {n["type"] for n in dictionary.nodes.values()}:
        forms[kind] = sorted(
            name
            for name, identifiers in dictionary.names.items()
            if any(dictionary.nodes[i]["type"] == kind for i in identifiers)
        )
    counts = Counter()
    for row in reference.values():
        mentions = {e["id"]: e for e in json.loads(row["entities_json"])}
        extraction = Extraction(row["text"])
        mapped = {ident: extraction.mention(e["start"], e["end"], e["type"]) for ident, e in mentions.items()}
        extractor.link(extraction)
        for link in json.loads(row["links_json"]):
            target = link["target"]
            if target in ("NIL", "UNRESOLVED", ""):
                continue
            ident = link["entity"]
            e = mentions[ident]
            kind, value = e["type"], e["text"]
            _, exact, _ = dictionary.resolve(value, kind, fuzzy=False)
            variants = get_close_matches(key(value), forms[kind], n=3, cutoff=0.88) if len(value) >= 5 else []
            fuzzy = {
                i for name in variants for i in dictionary.names[name] if dictionary.nodes[i]["type"] == kind
            }
            counts[kind, "support"] += 1
            counts[kind, "exact_candidate_hit"] += target in exact
            counts[kind, "exact_or_fuzzy_candidate_hit"] += target in set(exact) | fuzzy
            counts[kind, "oracle_mention_correct_link"] += extraction.links.get(mapped[ident]) == target
            counts[kind, "oracle_mention_emitted_link"] += mapped[ident] in extraction.links
    return [
        {
            "type": kind,
            **{
                name: counts[kind, name]
                for name in (
                    "support",
                    "exact_candidate_hit",
                    "exact_or_fuzzy_candidate_hit",
                    "oracle_mention_correct_link",
                    "oracle_mention_emitted_link",
                )
            },
        }
        for kind in sorted(forms)
    ]


def shift_diagnostics(reference, predictions, dictionary, seen, candidate_predictions):
    counts = Counter()
    for sid, row in reference.items():
        expected = spans(row)
        found = spans(predictions[sid])
        pool = set(candidates(candidate_predictions, sid))
        for a, b, kind in expected:
            surface = row["text"][a:b]
            seen_status = "seen_surface" if (kind, key(surface)) in seen else "unseen_surface"
            length = "long" if len(row["text"]) >= 500 else "short"
            _, aliases, _ = dictionary.resolve(surface, kind, fuzzy=False)
            alias = "catalogue_match" if aliases else "no_catalogue_match"
            labels = (kind, seen_status, length, alias)
            counts[labels, "support"] += 1
            counts[labels, "exact_hit"] += (a, b, kind) in found
            counts[labels, "candidate_hit"] += (a, b, kind) in pool
            counts[labels, "boundary_error"] += (a, b, kind) not in found and any(
                a < y and x < b and kind == t for x, y, t in found
            )
            counts[labels, "wrong_type_exact_boundary"] += (a, b, kind) not in found and any(
                (a, b) == (x, y) and kind != t for x, y, t in found
            )
    return [
        dict(zip(("type", "seen", "length", "alias"), group, strict=True))
        | {
            k: counts[group, k]
            for k in ("support", "exact_hit", "candidate_hit", "boundary_error", "wrong_type_exact_boundary")
        }
        for group in sorted({group for group, _ in counts})
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    parent = args.parent
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    dictionary = Dictionary(read_json(CATALOGUE))
    windows = load_windows()
    dev, dev_windows = development_split(windows)
    val, val_windows = benchmark_split(parent, "validation", windows)
    extractor = CareerExtractor(dictionary, dev)
    iter06 = parent / "iterations/iter06"
    dev_preds = read_json(iter06 / "development_predictions.json")
    val_preds = read_json(iter06 / "validation_predictions.json")
    x, y = [], []
    for sid, row in dev.items():
        expected = spans(row)
        for c, origins in candidates(dev_preds, sid).items():
            x.append(span_features(dev_windows[sid]["text"], c, origins))
            y.append(c in expected)
    model = make_pipeline(DictVectorizer(), LogisticRegression(max_iter=600, random_state=20261216))
    model.fit(x, y)
    evaluated = {}
    metrics = []
    base = score(val, val_preds["typed_hybrid_rules"], schema["entities"])
    metrics.extend(flatten(base, "validation", "iter06"))
    pools = {sid: candidates(val_preds, sid) for sid in val}
    probabilities = {
        sid: model.predict_proba([span_features(val[sid]["text"], c, s) for c, s in pool.items()])[:, 1]
        if pool
        else []
        for sid, pool in pools.items()
    }
    for cutoff in (0.25, 0.4, 0.55, 0.7):
        label = f"supervised_span_{cutoff}"
        predictions = {
            sid: rerank(
                val_windows[sid],
                val_preds["typed_hybrid_rules"][sid],
                pool,
                probabilities[sid],
                cutoff,
                extractor,
            )
            for sid, pool in pools.items()
        }
        evaluated[label] = score(val, predictions, schema["entities"])
        metrics.extend(flatten(evaluated[label], "validation", label))
    evaluated = {"iter06": base, **evaluated}
    decision = max(
        evaluated,
        key=lambda label: sum(evaluated[label][task]["micro"]["f1"] for task in ("NER", "EL", "RE_MENTION")),
    )
    atomic_json(
        output / "validation_selection.json",
        {
            "arm": decision,
            "criterion": "sum of validation NER, EL, and exact-span RE Micro-F1",
            "training_spans": len(x),
            "positive_spans": sum(y),
            "runner_sha256": sha256(Path(__file__)),
            "parent_selection_sha256": sha256(parent / "selection_lock.json"),
        },
    )
    write_table(output / "validation_metrics.csv", metrics)
    import joblib

    joblib.dump(model, output / "local_span_model.joblib")
    test, _ = benchmark_split(parent, "test", windows)
    historical = read_json(parent / "iterations/final-test/test_predictions.json")
    seen = {(k, key(row["text"][a:b])) for row in dev.values() for a, b, k in spans(row)}
    for split, rows, preds in (
        ("development", dev, dev_preds),
        ("validation", val, val_preds),
        ("historical_test", test, historical),
    ):
        write_table(
            output / f"{split}_shift.csv",
            shift_diagnostics(rows, preds["typed_hybrid_rules"], dictionary, seen, preds),
        )
        write_table(output / f"{split}_linking.csv", linking_diagnostics(rows, dictionary, extractor))
    print(decision)
    for name, results in evaluated.items():
        print(
            name,
            {
                task: round(results[task]["micro"]["f1"], 4)
                for task in ("NER", "EL", "RE_MENTION", "RE_ENTITY")
            },
        )


if __name__ == "__main__":
    main()
