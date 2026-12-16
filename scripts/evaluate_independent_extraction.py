"""Lock an out-of-source test and score three existing extraction pipelines."""

import argparse
from collections import Counter
import csv
from itertools import combinations
import json
from pathlib import Path
import re

import joblib
import yaml

from compare_career_ai import Predictions, apply_validated
from compile_extraction_reference import FIELDS, compile_sample
from extraction_generalization import candidates, rerank, span_features
from run_extraction_improvement import (
    CATALOGUE,
    candidate_arms,
    development_split,
    load_windows,
    production_arms,
    read_rows,
)
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.career_extraction import CareerExtractor
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_scoring import flatten, oracle_rows, score
from vietmusicgraph.workflows.career_inference import infer_topic

TYPES = dict(
    zip(
        "ASCLOGV",
        ("Artist", "Song", "Competition", "Album", "Organization", "Genre", "Collective"),
        strict=True,
    )
)
RELATIONS = dict(
    zip("WPMT", ("WROTE_EXCLUSIVELY_FOR", "PERFORMED_WITH", "MANAGED_BY", "COACHED_BY"), strict=True)
)
SCHEMA = Path("configs/graph_schema.yaml")
SEED = 20261216


def source_docs(caches):
    return {path.stem: read_json(path) for cache in caches for path in cache.glob("*.json")}


def annotation_block(spec):
    block = {key: [] for key in "E=LR"}
    for field in spec:
        code, _, value = field.partition(":")
        if code in TYPES:
            block["E"].extend([name.strip(), TYPES[code]] for name in value.split(";"))
        elif code == "=":
            block["="].append(value.split(">"))
        elif code in RELATIONS:
            block["R"].append([RELATIONS[code], *value.split(">")])
        elif code in {"P*", "M*"}:
            names = value.split(";")
            pairs = combinations(names, 2) if code == "P*" else ((name, names[-1]) for name in names[:-1])
            block["R"].extend([RELATIONS[code[0]], left, right] for left, right in pairs)
        elif code:
            raise ValueError(f"Unknown annotation tag {code}")
    return block


def lock(args, files):
    documents = source_docs(args.cache)
    previews = read_json(CATALOGUE)
    dictionary = Dictionary(previews)
    schema = yaml.safe_load(SCHEMA.read_text(encoding="utf8"))
    records, reference, source_manifest = [], [], {}
    passages = set()
    for line in args.annotations.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        location, *spec = [part.strip() for part in line.split("|")]
        document, idx = location.split()
        row = documents[document]
        text = "\n\n".join(row["paragraphs"][int(index)] for index in idx.split("+"))
        normalized = " ".join(re.findall(r"\w+", text.casefold()))
        if normalized in passages:
            raise ValueError(f"Repeated paragraph {location}")
        passages.add(normalized)
        sid = f"{document}-{idx.replace(chr(43), chr(45))}"
        record = dict(
            sample_id=sid,
            chunk_id=sid,
            document_id=document,
            source_url=row["url"],
            text=text,
            start=0,
            related_entity_ids=[],
            split="test",
            selection=row["group"],
            source_revision=None,
        )
        records.append(record)
        item = compile_sample(record, annotation_block(spec), dictionary, schema)
        item.update(reviewer="AI-assisted reference, author review pending", review_status="COMPLETE")
        reference.append(item)
        source_manifest[document] = {"event": row["event"], "url": row["url"], "group": row["group"]}
    support = Counter(r["type"] for row in reference for r in json.loads(row["relations_json"]))
    if set(support) != set(RELATIONS.values()):
        raise ValueError(f"Missing positive relation groups: {support}")
    args.output.mkdir(parents=True, exist_ok=False)
    files["windows"].write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf8"
    )
    with files["reference"].open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(reference)
    atomic_json(
        files["lock"],
        {
            "sha256": {key: sha256(path) for key, path in files.items() if key != "lock"},
            "source_documents": source_manifest,
            "samples": len(reference),
            "negative_passages": sum(row["is_negative"] == "true" for row in reference),
            "relation_support": dict(support),
            "selection": "Preselected validation span reranker 0.25 with iter06 linking and relation logic",
            "seed": SEED,
            "reference_review": "AI-assisted, author adjudication pending",
        },
    )


def evaluate(args, files):
    receipt = read_json(files["lock"])
    for key, digest in receipt["sha256"].items():
        if key == "runner" and args.runner_amendment:
            amendment = read_json(args.runner_amendment)
            if amendment["original_runner_sha256"] != digest:
                raise ValueError("Runner amendment does not match the original lock")
            digest = amendment["amended_runner_sha256"]
        if sha256(files[key]) != digest:
            raise ValueError(f"{key} changed after locking")
    rows = {
        row["chunk_id"]: row
        for row in map(json.loads, files["windows"].read_text(encoding="utf8").splitlines())
    }
    references = read_rows(files["reference"])
    snapshot = CATALOGUE.parent
    inference = args.output / "topic_inference"
    summary = infer_topic(Path.cwd(), args.output, args.output, len(rows), snapshot=snapshot)
    if summary["attempted_windows"] != len(rows):
        raise ValueError(f"Inference coverage incomplete: {summary}")
    schema = yaml.safe_load(SCHEMA.read_text(encoding="utf8"))
    dictionary = Dictionary(read_json(CATALOGUE))
    dev, _ = development_split(load_windows())
    extractor = CareerExtractor(dictionary, dev)
    production = production_arms(references, rows, dictionary, schema, inference=inference)
    typed = candidate_arms(references, rows, extractor, production)
    predictions = {
        "production_hybrid": production["production_hybrid"],
        "iter06": typed["typed_hybrid_rules"],
        "iter06_oracle": typed["typed_hybrid_rules_oracle"],
        "span_025": {},
        "production_oracle": {},
    }
    candidate_inputs = {**production, **typed}
    reranker = joblib.load(args.checkpoint)
    for sid, window in rows.items():
        pool = candidates(candidate_inputs, sid)
        evidence = [span_features(window["text"], span, origins) for span, origins in pool.items()]
        probabilities = reranker.predict_proba(evidence)[:, 1] if evidence else []
        predictions["span_025"][sid] = rerank(
            window, predictions["iter06"][sid], pool, probabilities, 0.25, extractor
        )
        oracle = oracle_rows({sid: references[sid]})[sid]
        output = Predictions(window["text"], dictionary)
        links = {link["entity"]: link["target"] for link in json.loads(oracle["links_json"])}
        for entity in json.loads(oracle["entities_json"]):
            mention = output.mention(entity["start"], entity["end"], entity["type"])
            if mention and links.get(entity["id"]) not in {None, "UNRESOLVED", "NIL"}:
                output.links[mention] = links[entity["id"]]
        name = sid + ".json"
        retry = inference / "retries" / name
        apply_validated(
            output,
            window,
            read_json(retry if retry.is_file() else inference / "windows" / name),
            dictionary,
            schema,
        )
        predictions["production_oracle"][sid] = output.row()
    predictions["span_025_oracle"] = predictions["iter06_oracle"]
    metrics = {name: score(references, pred, schema["entities"]) for name, pred in predictions.items()}
    atomic_json(args.output / "local_predictions.json", predictions)
    atomic_json(args.output / "metrics.json", metrics)
    write_table(
        args.output / "metrics.csv",
        [row for name, values in metrics.items() for row in flatten(values, "independent_test", name)],
    )
    print(
        {
            a: {m: round(s[m]["micro"]["f1"], 4) for m in ("NER", "EL", "RE_MENTION")}
            for a, s in metrics.items()
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("lock", "evaluate"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, action="append", required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--runner-amendment", type=Path)
    args = parser.parse_args()
    files = dict(
        windows=args.output / "topic_extraction_windows.jsonl",
        reference=args.output / "reference.csv",
        annotations=args.annotations,
        catalogue=CATALOGUE,
        config=Path("configs/corpus_model.yaml"),
        schema=SCHEMA,
        checkpoint=args.checkpoint,
        runner=Path(__file__),
        lock=args.output / "test.lock.json",
    )
    (lock if args.action == "lock" else evaluate)(args, files)


if __name__ == "__main__":
    main()
