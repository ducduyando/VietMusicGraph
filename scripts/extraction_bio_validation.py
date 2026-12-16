"""Learn Artist and Song BIO tags from the development reference and compare on validation."""

import argparse
from pathlib import Path

import joblib
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
import yaml

from extraction_generalization import FOCUS, TOKEN, spans
from run_extraction_improvement import CATALOGUE, benchmark_split, development_split, load_windows
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.career_extraction import CareerExtractor, Extraction
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_scoring import flatten, score


def features(tokens, i):
    """Lexical and orthographic features shared across entity surfaces."""
    result = {}
    for offset in range(-2, 3):
        at = i + offset
        if not 0 <= at < len(tokens):
            continue
        value = tokens[at].group()
        normalized = value.casefold()
        result[f"{offset}/token"] = normalized
        result[f"{offset}/initcap"] = value[0].isupper()
        result[f"{offset}/capital"] = value.isupper()
        result[f"{offset}/digits"] = value.isdecimal()
        for length in (2, 3, 4):
            result[f"{offset}/prefix/{length}"] = normalized[:length]
            result[f"{offset}/suffix/{length}"] = normalized[-length:]
    return result


def training(reference):
    x, y = [], []
    for row in reference.values():
        tokens = list(TOKEN.finditer(row["text"]))
        target = {}
        for a, b, kind in sorted(spans(row)):
            if kind not in FOCUS:
                continue
            contained = [i for i, m in enumerate(tokens) if a <= m.start() < m.end() <= b]
            if contained and tokens[contained[0]].start() == a and tokens[contained[-1]].end() == b:
                for offset, i in enumerate(contained):
                    target[i] = ("I-" if offset else "B-") + kind
        x.extend(features(tokens, i) for i in range(len(tokens)))
        y.extend(target.get(i, "O") for i in range(len(tokens)))
    return x, y


def decode(tokens, labels):
    result = []
    current = None
    for token, label in zip(tokens, labels, strict=True):
        if label == "O":
            if current:
                result.append(current)
            current = None
            continue
        prefix, kind = label.split("-", 1)
        if prefix == "I" and current and current[2] == kind:
            current = (current[0], token.end(), kind)
        else:
            if current:
                result.append(current)
            current = (token.start(), token.end(), kind)
    if current:
        result.append(current)
    return result


def token_spans(text, model, threshold):
    tokens = list(TOKEN.finditer(text))
    if not tokens:
        return []
    probabilities = model.predict_proba([features(tokens, i) for i in range(len(tokens))])
    classes = model.classes_
    labels = [classes[row.argmax()] if row.max() >= threshold else "O" for row in probabilities]
    return decode(tokens, labels)


def project(window, baseline, generated, union, extractor):
    original = spans(baseline)
    if union:
        additions = {c for c in generated if not any(c[0] < b and a < c[1] for a, b, _ in original)}
        chosen = original | additions
    else:
        chosen = {s for s in original if s[2] not in FOCUS}
        chosen.update(c for c in generated if not any(c[0] < b and a < c[1] for a, b, _ in chosen))
    result = Extraction(window["text"])
    for a, b, kind in sorted(chosen):
        result.mention(a, b, kind)
    extractor.link(result)
    return extractor.relations(result, window).row()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    windows = load_windows()
    dev, _ = development_split(windows)
    validation, val_windows = benchmark_split(args.parent, "validation", windows)
    baseline = read_json(args.parent / "iterations/iter06/validation_predictions.json")["typed_hybrid_rules"]
    extractor = CareerExtractor(Dictionary(read_json(CATALOGUE)), dev)
    x, y = training(dev)
    model = make_pipeline(DictVectorizer(), LogisticRegression(max_iter=600, random_state=20261216))
    model.fit(x, y)
    joblib.dump(model, args.output / "local_bio_model.joblib")
    results = []
    for threshold in (0.4, 0.55, 0.7):
        for union in (False, True):
            predictions = {
                sid: project(
                    val_windows[sid],
                    baseline[sid],
                    token_spans(row["text"], model, threshold),
                    union,
                    extractor,
                )
                for sid, row in validation.items()
            }
            label = f"bio_{'union' if union else 'replace'}_{threshold}"
            scores = score(validation, predictions, schema["entities"])
            results.extend(flatten(scores, "validation", label))
            print(
                label, {task: round(scores[task]["micro"]["f1"], 4) for task in ("NER", "EL", "RE_MENTION")}
            )
    write_table(args.output / "validation_metrics.csv", results)
    atomic_json(
        args.output / "protocol.json",
        {
            "training_tokens": len(x),
            "labeled_entity_tokens": sum(k != "O" for k in y),
            "parent_selection_sha256": sha256(args.parent / "selection_lock.json"),
            "runner_sha256": sha256(Path(__file__)),
            "seed": 20261216,
            "test_scored": False,
        },
    )


if __name__ == "__main__":
    main()
