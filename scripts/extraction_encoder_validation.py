"""Compare frozen PhoBERT and XLM-R contextual token classifiers on validation."""

import argparse
from collections import Counter
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import torch
from huggingface_hub import hf_hub_download
from transformers import AutoModel, AutoTokenizer
import yaml

from extraction_bio_validation import decode, project
from extraction_generalization import FOCUS, TOKEN, spans
from run_extraction_improvement import CATALOGUE, benchmark_split, development_split, load_windows
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.career_extraction import CareerExtractor
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_scoring import flatten, score

MODELS = {"phobert": "vinai/phobert-base-v2", "xlmr": "FacebookAI/xlm-roberta-base"}


def pack(tokens, tokenizer, limit=190):
    pieces, owners = [], []
    for i, token in enumerate(tokens):
        ids = tokenizer.encode(token.group(), add_special_tokens=False) or [tokenizer.unk_token_id]
        if pieces and len(pieces) + len(ids) > limit:
            yield pieces, owners
            pieces, owners = [], []
        pieces.extend(ids)
        owners.extend([i] * len(ids))
    if pieces:
        yield pieces, owners


def sentencepiece_chunks(text, tokens, tokenizer, limit=190):
    encoded = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True, verbose=False)
    pieces, owners = [], []
    current = 0
    for piece, (start, end) in zip(encoded["input_ids"], encoded["offset_mapping"], strict=True):
        while current < len(tokens) and tokens[current].end() <= start:
            current += 1
        if current == len(tokens) or tokens[current].start() >= end:
            continue
        if len(pieces) >= limit and owners[-1] != current:
            yield pieces, owners
            pieces, owners = [], []
        pieces.append(piece)
        owners.append(current)
    if pieces:
        yield pieces, owners


def embeddings(rows, tokenizer, encoder, marker, full_context):
    chunks, token_sets = [], {}
    for sid, row in rows.items():
        tokens = list(TOKEN.finditer(row["text"]))
        token_sets[sid] = tokens
        packed = (
            sentencepiece_chunks(row["text"], tokens, tokenizer) if full_context else pack(tokens, tokenizer)
        )
        chunks.extend((sid, ids, owners) for ids, owners in packed)
    width = encoder.config.hidden_size
    vectors = {sid: np.zeros((len(tokens), width), np.float32) for sid, tokens in token_sets.items()}
    counts = {sid: np.zeros(len(tokens), np.int32) for sid, tokens in token_sets.items()}
    with torch.inference_mode():
        for i in range(0, len(chunks), 8):
            chunk = chunks[i : i + 8]
            encoded = [[tokenizer.bos_token_id, *ids, tokenizer.eos_token_id] for _, ids, _ in chunk]
            length = max(map(len, encoded))
            ids = [x + [tokenizer.pad_token_id] * (length - len(x)) for x in encoded]
            masks = [[1] * len(x) + [0] * (length - len(x)) for x in encoded]
            values = encoder(
                input_ids=torch.tensor(ids), attention_mask=torch.tensor(masks)
            ).last_hidden_state.numpy()
            for j, (sid, piece_ids, owners) in enumerate(chunk):
                if encoded[j][1 : 1 + len(piece_ids)] != piece_ids:
                    raise ValueError("Unexpected tokenizer special-token layout")
                np.add.at(vectors[sid], owners, values[j, 1 : 1 + len(owners)])
                np.add.at(counts[sid], owners, 1)
            if i % 32 == 0:
                print(marker, i + len(chunk), "/", len(chunks), flush=True)
    return token_sets, {sid: v / np.maximum(counts[sid][:, None], 1) for sid, v in vectors.items()}


def gold_tags(tokens, row):
    labels = ["O"] * len(tokens)
    for a, b, kind in sorted(spans(row)):
        if kind not in FOCUS:
            continue
        inside = [i for i, m in enumerate(tokens) if a <= m.start() < m.end() <= b]
        if inside and tokens[inside[0]].start() == a and tokens[inside[-1]].end() == b:
            for j, i in enumerate(inside):
                labels[i] = ("I-" if j else "B-") + kind
    return labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--balanced-head", action="store_true")
    parser.add_argument("--full-context", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(6)
    torch.manual_seed(20261216)
    torch.set_grad_enabled(False)
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    windows = load_windows()
    dev, _ = development_split(windows)
    val, val_windows = benchmark_split(args.parent, "validation", windows)
    baseline = read_json(args.parent / "iterations/iter06/validation_predictions.json")["typed_hybrid_rules"]
    extractor = CareerExtractor(Dictionary(read_json(CATALOGUE)), dev)
    checkpoint = MODELS[args.model]
    revision = Path(hf_hub_download(checkpoint, "config.json")).parent.name
    encoder = AutoModel.from_pretrained(checkpoint, revision=revision, use_safetensors=True).eval()
    parameters = sum(p.numel() for p in encoder.parameters())
    if parameters > 9_000_000_000:
        raise ValueError("Parameter cap")
    tokenizer = AutoTokenizer.from_pretrained(checkpoint, revision=revision, use_fast=args.full_context)
    if args.full_context and not tokenizer.is_fast:
        raise ValueError("Full-context alignment requires a fast tokenizer")
    atomic_json(
        args.output / "protocol.json",
        {
            "checkpoint": checkpoint,
            "revision": revision,
            "encoder_parameters": parameters,
            "method": "frozen encoder and supervised BIO linear head; punctuation/whitespace token alignment",
            "head": "standardized balanced" if args.balanced_head else "unscaled unweighted",
            "full_context_tokenization": args.full_context,
            "seed": 20261216,
            "runner_sha256": sha256(Path(__file__)),
            "test_scored": False,
            "parent_selection_sha256": sha256(args.parent / "selection_lock.json"),
        },
    )
    dt, dv = embeddings(dev, tokenizer, encoder, "development", args.full_context)
    vt, vv = embeddings(val, tokenizer, encoder, "validation", args.full_context)
    np.savez_compressed(args.output / "local_development_vectors.npz", **dv)
    np.savez_compressed(args.output / "local_validation_vectors.npz", **vv)
    tags = [label for sid, row in dev.items() for label in gold_tags(dt[sid], row)]
    head = (
        make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=800, class_weight="balanced", random_state=20261216),
        )
        if args.balanced_head
        else LogisticRegression(max_iter=400, random_state=20261216)
    )
    head.fit(np.concatenate(list(dv.values())), tags)
    joblib.dump(head, args.output / "local_bio_head.joblib")
    print("training tag counts", dict(Counter(tags)), flush=True)
    probs = {sid: head.predict_proba(v) for sid, v in vv.items()}
    results = []
    for threshold in (0.4, 0.55, 0.7):
        for union in (False, True):
            label = f"{args.model}_{'union' if union else 'replace'}_{threshold}"
            generated = {
                sid: decode(
                    vt[sid], [head.classes_[r.argmax()] if r.max() >= threshold else "O" for r in probs[sid]]
                )
                for sid in val
            }
            predictions = {
                sid: project(val_windows[sid], baseline[sid], generated[sid], union, extractor) for sid in val
            }
            metrics = score(val, predictions, schema["entities"])
            results.extend(flatten(metrics, "validation", label))
            print(
                label,
                {k: round(metrics[k]["micro"]["f1"], 4) for k in ("NER", "EL", "RE_MENTION")},
                flush=True,
            )
    write_table(args.output / "validation_metrics.csv", results)


if __name__ == "__main__":
    main()
