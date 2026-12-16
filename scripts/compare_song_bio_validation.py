"""Compare Song-only lexical BIO additions on the existing validation split."""

import argparse
from pathlib import Path

import joblib
import yaml

from extraction_bio_validation import project, token_spans
from extraction_xlmr_finetune import span_baseline
from run_extraction_improvement import CATALOGUE, benchmark_split, development_split, load_windows
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.career_extraction import CareerExtractor
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_scoring import flatten, score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--span-model", type=Path, required=True)
    parser.add_argument("--bio-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    windows = load_windows()
    dev, _ = development_split(windows)
    val, val_windows = benchmark_split(args.parent, "validation", windows)
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    extractor = CareerExtractor(Dictionary(read_json(CATALOGUE)), dev)
    previous = read_json(args.parent / "iterations/iter06/validation_predictions.json")
    base = span_baseline(val, val_windows, previous, joblib.load(args.span_model), extractor)
    lexical = joblib.load(args.bio_model)
    results = {"span_025": score(val, base, schema["entities"])}
    for cutoff in (0.4, 0.55, 0.7):
        predicted = {}
        for sid, row in val.items():
            extra = [span for span in token_spans(row["text"], lexical, cutoff) if span[2] == "Song"]
            predicted[sid] = project(val_windows[sid], base[sid], extra, True, extractor)
        results[f"span_025_song_bio_{cutoff}"] = score(val, predicted, schema["entities"])
    write_table(
        args.output / "validation_metrics.csv",
        [row for arm, result in results.items() for row in flatten(result, "validation", arm)],
    )
    atomic_json(
        args.output / "protocol.json",
        {
            "span_sha256": sha256(args.span_model),
            "bio_sha256": sha256(args.bio_model),
            "validation_reference_sha256": sha256(args.parent / "benchmark/validation_reference.csv"),
            "runner_sha256": sha256(Path(__file__)),
            "test_scored": False,
        },
    )
    print(
        {
            arm: {task: metrics[task]["micro"]["f1"] for task in ("NER", "EL", "RE_MENTION")}
            for arm, metrics in results.items()
        }
    )


if __name__ == "__main__":
    main()
