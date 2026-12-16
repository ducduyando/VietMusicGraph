"""Fine-tune XLM-R upper encoder layers on source-separated development passages."""

import argparse
from collections import Counter
from pathlib import Path

from huggingface_hub import hf_hub_download
import joblib
import torch
from torch import nn
from transformers import AutoModel, AutoTokenizer
import yaml

from extraction_bio_validation import decode, project
from extraction_encoder_validation import gold_tags, sentencepiece_chunks
from extraction_generalization import TOKEN, candidates, rerank, span_features, spans
from run_extraction_improvement import CATALOGUE, benchmark_split, development_split, load_windows
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.career_extraction import CareerExtractor
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_scoring import flatten, score


LABELS = ("O", "B-Artist", "I-Artist", "B-Song", "I-Song")
SEED = 20261216
MODEL_ID = "FacebookAI/xlm-roberta-base"


def examples(rows, tokenizer, *, training):
    chunks, tokens = [], {}
    for sid, row in rows.items():
        text = row["text"]
        tokens[sid] = list(TOKEN.finditer(text))
        labels = gold_tags(tokens[sid], row) if training else []
        for ids, owners in sentencepiece_chunks(text, tokens[sid], tokenizer, limit=144):
            first = [i + 1 for i, owner in enumerate(owners) if i == 0 or owner != owners[i - 1]]
            selected = [owners[i - 1] for i in first]
            targets = [LABELS.index(labels[i]) for i in selected] if training else []
            chunks.append(
                (sid, [tokenizer.bos_token_id, *ids, tokenizer.eos_token_id], first, selected, targets)
            )
    return chunks, tokens


def forward(encoder, head, batch, pad, device):
    width = max(len(row[1]) for row in batch)
    ids = torch.tensor([row[1] + [pad] * (width - len(row[1])) for row in batch], device=device)
    hidden = encoder(input_ids=ids, attention_mask=ids.ne(pad)).last_hidden_state
    return head(torch.cat([hidden[i, row[2]] for i, row in enumerate(batch)]))


@torch.inference_mode()
def predict(encoder, head, chunks, tokens, pad, device):
    encoder.eval()
    head.eval()
    emissions = {sid: [("O", 1.0)] * len(items) for sid, items in tokens.items()}
    for i in range(0, len(chunks), 8):
        batch = chunks[i : i + 8]
        scores, classes = forward(encoder, head, batch, pad, device).softmax(-1).max(-1)
        values = iter(zip(classes.tolist(), scores.tolist(), strict=True))
        for sid, _, _, selected, _ in batch:
            for owner in selected:
                kind, score_value = next(values)
                emissions[sid][owner] = (LABELS[kind], score_value)
    return emissions


def span_baseline(rows, windows, predictions, span_model, extractor):
    output = {}
    for sid, row in rows.items():
        pool = candidates(predictions, sid)
        baseline = predictions["typed_hybrid_rules"][sid]
        evidence = [span_features(row["text"], item, origins) for item, origins in pool.items()]
        scores = span_model.predict_proba(evidence)[:, 1] if evidence else []
        output[sid] = rerank(windows[sid], baseline, pool, scores, 0.25, extractor)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--span-checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--outside-weight", type=float, default=1.0)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    torch.manual_seed(SEED)
    torch.set_num_threads(6)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    revision = Path(hf_hub_download(MODEL_ID, "config.json")).parent.name
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=revision, use_fast=True)
    encoder = AutoModel.from_pretrained(MODEL_ID, revision=revision, use_safetensors=True)
    encoder.requires_grad_(False)
    layer = encoder.encoder.layer[-1]
    layer.requires_grad_(True)
    trainable = list(layer.parameters())
    head = nn.Linear(encoder.config.hidden_size, len(LABELS)).to(device)
    encoder.to(device)
    if args.resume:
        checkpoint = torch.load(args.resume, map_location=device, weights_only=True)
        layer.load_state_dict(checkpoint["layer"])
        head.load_state_dict(checkpoint["head"])
    optimizer = torch.optim.AdamW(
        [{"params": trainable, "lr": 3e-5}, {"params": head.parameters(), "lr": 4e-4}]
    )
    windows = load_windows()
    dev, _ = development_split(windows)
    val, val_windows = benchmark_split(args.parent, "validation", windows)
    extractor = CareerExtractor(Dictionary(read_json(CATALOGUE)), dev)
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    validation_predictions = read_json(args.parent / "iterations/iter06/validation_predictions.json")
    baseline = validation_predictions["typed_hybrid_rules"]
    combined = span_baseline(
        val, val_windows, validation_predictions, joblib.load(args.span_checkpoint), extractor
    )
    dev_chunks, _ = examples(dev, tokenizer, training=True)
    val_chunks, val_tokens = examples(val, tokenizer, training=False)
    counts = Counter(label for chunk in dev_chunks for label in chunk[-1])
    weights = torch.tensor(
        [min(4.0, (counts[0] / counts[i]) ** 0.35) for i in range(len(LABELS))], device=device
    )
    weights[0] = args.outside_weight
    random = torch.Generator().manual_seed(SEED)
    results = []
    for arm, rows in (("iter06", baseline), ("span_0.25", combined)):
        results.extend(flatten(score(val, rows, schema["entities"]), "validation", arm))
    best = (-1.0, None)
    for epoch in range(1, args.epochs + 1):
        encoder.eval()
        layer.train()
        head.train()
        order = torch.randperm(len(dev_chunks), generator=random).tolist()
        losses = []
        for i in range(0, len(order), 4):
            batch = [dev_chunks[k] for k in order[i : i + 4]]
            target = torch.tensor([label for chunk in batch for label in chunk[-1]], device=device)
            optimizer.zero_grad(set_to_none=True)
            logits = forward(encoder, head, batch, tokenizer.pad_token_id, device)
            loss = nn.functional.cross_entropy(logits, target, weight=weights)
            loss.backward()
            optimizer.step()
            losses.append(loss.item())
        print(f"Epoch {epoch}: loss {sum(losses) / len(losses):.4f}", flush=True)
        outputs = predict(encoder, head, val_chunks, val_tokens, tokenizer.pad_token_id, device)
        for cutoff in (0.3, 0.5, 0.7, 0.85):
            predictions = {}
            seen_surfaces = {
                (kind, row["text"][start:end].casefold())
                for row in dev.values()
                for start, end, kind in spans(row)
            }
            unseen_hits = unseen_total = 0
            for sid, row in val.items():
                tags = [label if confidence >= cutoff else "O" for label, confidence in outputs[sid]]
                predictions[sid] = project(
                    val_windows[sid], combined[sid], decode(val_tokens[sid], tags), True, extractor
                )
                selected = spans(predictions[sid])
                for start, end, kind in spans(row):
                    if (
                        kind in ("Artist", "Song")
                        and (kind, row["text"][start:end].casefold()) not in seen_surfaces
                    ):
                        unseen_total += 1
                        unseen_hits += (start, end, kind) in selected
            metrics = score(val, predictions, schema["entities"])
            arm = f"xlmr_span_epoch{epoch}_{cutoff}"
            results.extend(flatten(metrics, "validation", arm))
            f1 = {k: metrics[k]["micro"]["f1"] for k in ("NER", "EL", "RE_MENTION")}
            print(arm, f1, f"unseen Artist/Song: {unseen_hits}/{unseen_total}", flush=True)
            selection_score = sum(f1.values())
            if selection_score > best[0]:
                best = selection_score, arm
                torch.save(
                    {"layer": layer.state_dict(), "head": head.state_dict()}, args.output / "local_best.pt"
                )
        write_table(args.output / "validation_metrics.csv", results)
        atomic_json(
            args.output / "protocol.json",
            {
                "seed": SEED,
                "model": MODEL_ID,
                "revision": revision,
                "device": str(device),
                "outside_weight": args.outside_weight,
                "resume_sha256": sha256(args.resume) if args.resume else None,
                "epoch_completed": epoch,
                "selection": best[1],
                "trainable_encoder_parameters": sum(p.numel() for p in trainable),
                "span_checkpoint_sha256": sha256(args.span_checkpoint),
                "parent_selection_sha256": sha256(args.parent / "selection_lock.json"),
                "runner_sha256": sha256(Path(__file__)),
                "test_scored": False,
            },
        )


if __name__ == "__main__":
    main()
