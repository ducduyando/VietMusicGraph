"""One fixed type-specific NER and directed pair-classification experiment."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

import yaml

from compare_career_ai import Predictions, entity_relation_metrics, unscoped
from evaluate_career_gold import evaluate, load_rows
from remediate_career_acceptance import RELATION_LABELS, restored_spans
from run_career_heldout import NER_PROMPT, RE_PROMPT, array_schema, detected_entities, response
from score_career_heldout import apply_new_re
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings

FOCUS = ("WROTE_EXCLUSIVELY_FOR", "PERFORMED_WITH", "MANAGED_BY", "COACHED_BY")
CUES = {
    "WROTE_EXCLUSIVELY_FOR": r"(?:viết|sáng tác|chắp bút).{0,100}(?:riêng|độc quyền)",
    "PERFORMED_WITH": r"song ca|hát đôi|biểu diễn cùng|trình diễn cùng|hát cùng",
    "MANAGED_BY": r"quản lý|trực thuộc công ty",
    "COACHED_BY": r"huấn luyện viên|huấn luyện|học trò",
}
PROMPT = (
    "Phân loại từng cặp ID theo các nhãn được phép. F là thực thể đầu → thực thể sau; R là chiều ngược. "
    "Dùng toàn đoạn để giải đồng tham chiếu, kể cả hai câu liên tiếp. Không suy quan hệ từ việc nhắc tên gần nhau. "
    "Trả NO_RELATION khi không có quan hệ rõ. Với nhãn khác, trả evidence là nguyên văn đoạn liên tục ngắn nhất "
    "thể hiện quan hệ. Không thay đổi ID hoặc thêm cặp."
)
NEGATED = re.compile(r"\b(không phải|chưa từng|phủ nhận|tin đồn|dự kiến)\b", re.I)


def mentions(prediction, entries):
    for row in entries:
        prediction.mention(row["start"], row["end"], row["type"])
    return prediction


def hybrid_ner(text, detected, dictionary):
    """Add only unique Artist aliases without overlapping model mentions."""
    output = mentions(Predictions(text, dictionary), detected)
    for span in dictionary.spans(text):
        if span["type"] != "Artist" or not span["entity_id"]:
            continue
        if any(span["start"] < m["end"] and m["start"] < span["end"] for m in output.entities.values()):
            continue
        output.mention(span["start"], span["end"], "Artist")
    context = set(output.links.values())
    for m in output.entities.values():
        if m["type"] == "Artist" and m["id"] not in output.links:
            target, _, method = dictionary.resolve(m["text"], "Artist", context=context, fuzzy=False)
            if method == "two_context_neighbors":
                output.links[m["id"]] = target
    return output


def pair_candidates(entities):
    for i, a in enumerate(entities):
        for b in entities[i + 1 :]:
            if a["type"] == b["type"] == "Artist":
                labels = [
                    "F_PERFORMED_WITH",
                    "F_COACHED_BY",
                    "R_COACHED_BY",
                    "F_WROTE_EXCLUSIVELY_FOR",
                    "R_WROTE_EXCLUSIVELY_FOR",
                ]
            elif (a["type"], b["type"]) == ("Artist", "Organization"):
                labels = ["F_MANAGED_BY"]
            elif (a["type"], b["type"]) == ("Organization", "Artist"):
                labels = ["R_MANAGED_BY"]
            else:
                continue
            yield a, b, ["NO_RELATION", *labels]


def supported(text, a, b, label, quote):
    if (
        not quote
        or text.count(quote) != 1
        or not re.search(CUES[label], quote, re.I | re.S)
        or NEGATED.search(quote)
    ):
        return False
    start = text.index(quote)
    end = start + len(quote)
    hits = sum(start <= m["start"] and m["end"] <= end for m in (a, b))
    if hits == 2:
        return True
    # Permit one explicitly cited pronoun when the missing mention locally precedes the quote.
    missing = [m for m in (a, b) if not (start <= m["start"] and m["end"] <= end)]
    return (
        hits == 1
        and 0 <= start - missing[0]["end"] <= 180
        and bool(re.search(r"\b(cô|anh|ông|bà|họ)\b", quote, re.I))
    )


def classify(model, prediction, counters):
    raw = Predictions(prediction.text, prediction.dictionary)
    raw.entities = dict(prediction.entities)
    raw.links = dict(prediction.links)
    verified = Predictions(raw.text, raw.dictionary)
    verified.entities = dict(raw.entities)
    verified.links = dict(raw.links)
    pairs = list(pair_candidates(list(raw.entities.values())))
    for offset in range(0, len(pairs), 12):
        batch = pairs[offset : offset + 12]
        items = []
        fields = {}
        for i, (a, b, labels) in enumerate(batch):
            key = f"p{i}"
            items.append({"id": key, "subjects": [a, b], "labels": labels})
            fields[key] = {
                "type": "object",
                "properties": {"label": {"enum": labels}, "evidence": {"type": "string"}},
                "required": ["label", "evidence"],
                "additionalProperties": False,
            }
        shape = {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        }
        payload = json.dumps(
            {"text": raw.text, "definitions": {k: RELATION_LABELS[k] for k in FOCUS}, "pairs": items},
            ensure_ascii=False,
        )
        result = model.generate(PROMPT + "\n" + payload, shape)
        try:
            read = json.loads(result["text"])
            if not isinstance(read, dict) or set(read) != set(fields):
                raise ValueError("pair coverage")
        except (ValueError, TypeError):
            counters["malformed_pairs"] += len(batch)
            continue
        for i, (a, b, labels) in enumerate(batch):
            item = read[f"p{i}"]
            if not isinstance(item, dict) or item.get("label") not in labels:
                counters["invalid_class"] += 1
                continue
            label = item["label"]
            counters["pairs_classified"] += 1
            if label == "NO_RELATION":
                counters["no_relation"] += 1
                continue
            direction, predicate = label.split("_", 1)
            left, right = (a, b) if direction == "F" else (b, a)
            raw.relate(predicate, left["id"], right["id"])
            quote = item.get("evidence")
            if isinstance(quote, str) and supported(raw.text, left, right, predicate, quote):
                verified.relate(predicate, left["id"], right["id"])
            else:
                counters["rejected_evidence"] += 1
    return raw, verified


def freeform(model, text, entities, schema):
    output = array_schema(
        "relations",
        {
            "type": {"enum": list(FOCUS)},
            "source": {"type": "string"},
            "target": {"type": "string"},
            "evidence": {"type": "string"},
        },
    )
    return response(
        model,
        RE_PROMPT
        + "\n"
        + json.dumps(
            {"types": {k: schema["relations"][k] for k in FOCUS}, "text": text, "entities": entities},
            ensure_ascii=False,
        ),
        output,
        "relations",
    )


def development(args, dictionary, schema):
    gold = load_rows(args.development)
    baseline = load_rows(args.cached_development)
    after = {}
    for sid, row in gold.items():
        observed = baseline[sid]
        predicted = json.loads(observed["entities_json"])
        after[sid] = hybrid_ner(row["text"], predicted, dictionary).row()
    rows = []
    for label, data in (("cached_development", baseline), ("artist_hybrid_development", after)):
        tasks = evaluate(unscoped(gold), unscoped(data), schema)["tasks"]
        for task in ("NER", "EL"):
            for kind, entry in {"micro": tasks[task]["micro"], **tasks[task]["per_type"]}.items():
                rows.append({"arm": label, "task": task, "label": kind, **entry})
    write_table(args.output / "development.csv", rows)


def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    reference = read_json(args.reference.parent / "reference_lock.json")
    if sha256(args.reference) != reference["sha256"]:
        raise ValueError("Reference changed")
    gold = load_rows(args.reference)
    dictionary = Dictionary(read_json(args.catalogue))
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    config = yaml.safe_load(Path("configs/corpus_model.yaml").read_text(encoding="utf8"))
    config.update(context_tokens=4096, generation_tokens=1100, timeout_seconds=150)
    identity = {
        "script_sha256": sha256(Path(__file__)),
        "reference": reference,
        "catalogue_sha256": sha256(args.catalogue),
        "development_sha256": sha256(args.development),
        "cached_development_sha256": sha256(args.cached_development),
        "model_revision": config["primary_revision"],
        "focus": FOCUS,
        "pair_batch": 12,
        "method": "fixed before test generation; one controlled comparison",
    }
    atomic_json(args.output / "protocol.json", identity)
    development(args, dictionary, schema)
    model = inference_settings(Path.cwd(), config["primary_model"], args.output / "cache", config)
    if model.metadata["revision"] != config["primary_revision"]:
        raise ValueError("Model revision changed")
    output = array_schema("entities", {"text": {"type": "string"}, "type": {"enum": schema["entities"]}})
    arms = {
        k: {}
        for k in (
            "baseline",
            "hybrid_ner",
            "pair_end_raw",
            "pair_end_verified",
            "baseline_oracle",
            "pair_oracle_raw",
            "pair_oracle_verified",
        )
    }
    counts = Counter()
    for sid, row in gold.items():
        text = row["text"]

        def prompt(passage):
            return (
                NER_PROMPT
                + "\n"
                + json.dumps({"types": schema["entities"], "text": passage}, ensure_ascii=False)
            )

        cached = response(model, prompt(text), output, "entities")
        counts["ner_" + cached["status"] + ":" + str(cached["finish_reason"])] += 1
        old = detected_entities(
            [e for e in cached["items"] if isinstance(e, dict) and e.get("type") in schema["entities"]], text
        )
        base = Predictions(text, dictionary)
        apply_new_re(base, old, freeform(model, text, old, schema), schema, {})
        recovered = list(old)
        if cached["finish_reason"] == "length":
            counts["truncation_retried"] += 1
            sentences = list(re.finditer(r"[^.!?\n]+(?:[.!?]|$)", text))
            for hit in sentences:
                reply = response(model, prompt(hit[0]), output, "entities")
                for start, end, kind in restored_spans(reply["items"], hit[0], schema["entities"]):
                    recovered.append({"start": hit.start() + start, "end": hit.start() + end, "type": kind})
        hybrid = hybrid_ner(text, recovered, dictionary)
        oracle_entries = json.loads(row["entities_json"])
        oracle = mentions(Predictions(text, dictionary), oracle_entries)
        base_oracle = Predictions(text, dictionary)
        apply_new_re(base_oracle, oracle_entries, freeform(model, text, oracle_entries, schema), schema, {})
        pair_end, pair_verified = classify(model, hybrid, counts)
        oracle_raw, oracle_verified = classify(model, oracle, counts)
        for name, value in zip(
            arms,
            (base, hybrid, pair_end, pair_verified, base_oracle, oracle_raw, oracle_verified),
            strict=True,
        ):
            arms[name][sid] = value.row()
        print(f"{len(arms['baseline'])}/{len(gold)}", flush=True)
    rows = []
    for arm, data in arms.items():
        tasks = evaluate(unscoped(gold), unscoped(data), schema)["tasks"]
        tasks["RE_ID_OR_SURFACE"] = entity_relation_metrics(gold, data, schema)["tasks"]["RE"]
        for task, values in tasks.items():
            if "oracle" in arm and task in ("NER", "EL"):
                continue
            for label, entry in {"micro": values["micro"], **values["per_type"]}.items():
                if task.startswith("RE") and label not in (*FOCUS, "micro"):
                    continue
                rows.append({"arm": arm, "task": task, "label": label, **entry})
    write_table(args.output / "test.csv", rows)
    atomic_json(args.output / "private_predictions.json", arms)
    atomic_json(
        args.output / "audit.json",
        {"counts": dict(counts), "model": model.metadata, "options": model.options},
    )
    print(json.dumps([r for r in rows if r["label"] == "micro"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "development", "cached-development", "catalogue", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    run(parser.parse_args())
