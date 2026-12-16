"""Document-split, validation-selected extraction on the existing VietMusicGraph corpus."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

import yaml

from compare_career_ai import Predictions, unscoped
from evaluate_career_gold import evaluate, load_rows
from final_pair_acceptance import CUES, FOCUS, classify, hybrid_ner, pair_candidates
from remediate_career_acceptance import RELATION_LABELS
from run_career_heldout import NER_PROMPT, array_schema, detected_entities, response
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings

CONTEXT_TYPES = {
    "Song": r'(?:ca khúc|bài hát|đĩa đơn|single|MV)\s+["“]?\s*$',
    "Album": r'(?:album|EP|đĩa mở rộng)\s+["“]?\s*$',
    "Organization": r"(?:công ty(?:\s+(?:giải trí|quản lý))?|hãng đĩa)\s+$",
    "Collective": r"(?:nhóm(?: nhạc| nhạc nam| nhạc nữ)?|ban nhạc)\s+$",
}
EXAMPLES = [
    "A vừa ra mắt ca khúc do B sáng tác. Không có lời nào ghi dành riêng: NO_RELATION cho sáng tác độc quyền.",
    "A công bố tiết mục hôm qua. Cô song ca với B trong tiết mục đó: A và B cùng biểu diễn.",
    "A phát hành qua hãng B nhưng dưới sự quản lý của C: A thuộc C, không suy A thuộc quản lý của B.",
    "A và B cùng dự thi. A về đội huấn luyện viên C: A được C huấn luyện, không suy A được B huấn luyện.",
]
NEGATION = re.compile(r"\b(không phải|chưa từng|phủ nhận|tin đồn|dự kiến)\b", re.I)


def clone(pred):
    result = Predictions(pred.text, pred.dictionary)
    result.entities, result.links = dict(pred.entities), dict(pred.links)
    return result


def contextual_ner(text, detections, dictionary):
    base = hybrid_ner(text, detections, dictionary)
    revised = Predictions(text, dictionary)
    anchored = set(base.links.values())
    for item in base.entities.values():
        revised.mention(item["start"], item["end"], item["type"])
    # Require a local type cue and a known typed candidate. Do not introduce a global
    # non-Artist dictionary union or change original spans with a different type.
    for span in dictionary.spans(text):
        left, right = span["start"], span["end"]
        if any(left < m["end"] and m["start"] < right for m in revised.entities.values()):
            continue
        prefix = text[max(0, left - 52) : left]
        matches = [kind for kind, cue in CONTEXT_TYPES.items() if re.search(cue, prefix, re.I)]
        if len(matches) != 1:
            continue
        kind = matches[0]
        target, _, _ = dictionary.resolve(text[left:right], kind, context=anchored, fuzzy=False)
        if target:
            revised.links[revised.mention(left, right, kind)] = target
    for m in revised.entities.values():
        target, _, _ = dictionary.resolve(m["text"], m["type"], context=anchored, fuzzy=False)
        if target:
            revised.links[m["id"]] = target
    return revised


def pair_screen(text, left, right, labels):
    """Stage one: high-recall lexical candidates around either mention."""
    position = min(left["start"], right["start"])
    stop = max(left["end"], right["end"])
    span = text[max(0, position - 80) : min(len(text), stop + 120)]
    return len(span) <= 650 and any(
        re.search(CUES[label[2:]], span, re.I | re.S) for label in labels if label != "NO_RELATION"
    )


def evidence_supported(text, a, b, predicate, quote):
    """Accept two verbatim snippets, including a local antecedent in another sentence."""
    if not isinstance(quote, list) or not 1 <= len(quote) <= 2:
        return False
    bounds = []
    for snippet in quote:
        if not isinstance(snippet, str) or not snippet.strip() or text.count(snippet) != 1:
            return False
        start = text.index(snippet)
        bounds.append((start, start + len(snippet)))
    lo, hi = min(x[0] for x in bounds), max(x[1] for x in bounds)
    if hi - lo > 540 or any(NEGATION.search(x) for x in quote):
        return False
    if not any(re.search(CUES[predicate], x, re.I | re.S) for x in quote):
        return False
    return all(any(x <= m["start"] < m["end"] <= y for x, y in bounds) for m in (a, b))


def multilabel(model, pred, counts):
    raw, verified = clone(pred), clone(pred)
    screened = []
    for pair in pair_candidates(list(pred.entities.values())):
        if pair_screen(pred.text, *pair):
            screened.append(pair)
    counts["screened_pairs"] += len(screened)
    for off in range(0, len(screened), 10):
        batch = screened[off : off + 10]
        fields = {}
        inputs = []
        for i, (a, b, labels) in enumerate(batch):
            key = f"p{i}"
            options = [label for label in labels if label != "NO_RELATION"]
            fields[key] = {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["label", "evidence"],
                    "additionalProperties": False,
                    "properties": {
                        "label": {"enum": options},
                        "evidence": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 2,
                            "items": {"type": "string"},
                        },
                    },
                },
            }
            inputs.append({"id": key, "endpoints": [a, b], "allowed": options})
        shape = {
            "type": "object",
            "required": list(fields),
            "properties": fields,
            "additionalProperties": False,
        }
        payload = {
            "text": pred.text,
            "pairs": inputs,
            "examples": EXAMPLES,
            "definitions": {k: RELATION_LABELS[k] for k in FOCUS},
        }
        reply = model.generate(
            "Phân loại đa nhãn. F = đầu mút thứ nhất đến thứ hai; R = chiều ngược. "
            "Mảng rỗng nghĩa là không có quan hệ. Chỉ chấp nhận câu có bằng chứng; trích nguyên văn một hoặc hai "
            "đoạn, có thể dùng hai câu để giữ tiền ngữ của đại từ. Không suy từ hai tên cùng xuất hiện.\n"
            + json.dumps(payload, ensure_ascii=False),
            shape,
        )
        try:
            result = json.loads(reply["text"])
            if not isinstance(result, dict) or set(result) != set(fields):
                raise ValueError("incomplete pairs")
        except (TypeError, ValueError):
            counts["unparsed_pairs"] += len(batch)
            continue
        for i, (a, b, labels) in enumerate(batch):
            entries = result[f"p{i}"]
            if not isinstance(entries, list):
                counts["unparsed_pairs"] += 1
                continue
            for item in entries:
                if not isinstance(item, dict) or item.get("label") not in labels[1:]:
                    continue
                direction, kind = item["label"].split("_", 1)
                left, right = (a, b) if direction == "F" else (b, a)
                raw.relate(kind, left["id"], right["id"])
                if evidence_supported(pred.text, left, right, kind, item.get("evidence")):
                    verified.relate(kind, left["id"], right["id"])
                else:
                    counts["rejected_evidence"] += 1
    return raw, verified


def focus_rows(rows):
    out = {}
    for sid, row in rows.items():
        relations = [r for r in json.loads(row["relations_json"]) if r["type"] in FOCUS]
        out[sid] = {**row, "relations_json": json.dumps(relations), "is_negative": str(not relations).lower()}
    return unscoped(out)


def metrics(reference, predictions, schema):
    return evaluate(focus_rows(reference), focus_rows(predictions), schema)["tasks"]


def prediction_rows(gold, cached, dictionary, method):
    return {
        sid: method(row["text"], json.loads(cached[sid]["entities_json"]), dictionary).row()
        for sid, row in gold.items()
    }


def records(split, arm, tasks, wanted):
    for task in wanted:
        values = tasks[task]
        for label, result in {"micro": values["micro"], **values["per_type"]}.items():
            if task != "RE" or label in (*FOCUS, "micro"):
                yield {"split": split, "arm": arm, "task": task, "label": label, **result}


def load_ner(row, model, schema, counts):
    shape = array_schema("entities", {"text": {"type": "string"}, "type": {"enum": schema["entities"]}})
    text = row["text"]
    reply = response(
        model,
        NER_PROMPT + "\n" + json.dumps({"types": schema["entities"], "text": text}, ensure_ascii=False),
        shape,
        "entities",
    )
    counts["ner_" + reply["status"] + ":" + str(reply["finish_reason"])] += 1
    return detected_entities(
        [m for m in reply["items"] if isinstance(m, dict) and m.get("type") in schema["entities"]], text
    )


def run(args):
    out = args.output
    if (out / "metrics.csv").exists():
        raise FileExistsError("This run already has final metrics")
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    config = yaml.safe_load(Path("configs/corpus_model.yaml").read_text(encoding="utf8"))
    config.update(context_tokens=4096, generation_tokens=1100, timeout_seconds=150)
    prov = read_json(args.test.parent / "reference_provenance.json")
    if sha256(args.test) != prov["sha256"]:
        raise ValueError("Test reference changed")
    test = load_rows(args.test)
    whole = load_rows(args.development)
    source = load_rows(args.development_sources)
    cached = load_rows(args.cached)
    if {r["source_url"] for r in source.values()} & {r["source_url"] for r in test.values()}:
        raise ValueError("Source overlap")
    # Mix the bytes of the complete document ID for stable, non-lexical splitting.
    from hashlib import sha256 as hash_bytes

    val = {
        sid: r
        for sid, r in whole.items()
        if hash_bytes(source[sid]["document_id"].encode()).digest()[0] % 4 == 0
    }
    dev = {sid: r for sid, r in whole.items() if sid not in val}
    assert (
        dev
        and val
        and not ({source[s]["document_id"] for s in dev} & {source[s]["document_id"] for s in val})
    )
    dictionary = Dictionary(read_json(args.catalogue))
    result = []
    ner_scores = {}
    for method in (hybrid_ner, contextual_ner):
        for split, rows in (("development", dev), ("validation", val)):
            score = metrics(rows, prediction_rows(rows, cached, dictionary, method), schema)
            result.extend(records(split, method.__name__, score, ("NER", "EL")))
            if split == "validation":
                ner_scores[method.__name__] = sum(score[k]["micro"]["f1"] for k in ("NER", "EL")) / 2
    ner = hybrid_ner if ner_scores["hybrid_ner"] >= ner_scores["contextual_ner"] else contextual_ner
    chosen = []
    for predicate in FOCUS:
        found = [
            sid
            for sid, r in sorted(val.items())
            if any(e["type"] == predicate for e in json.loads(r["relations_json"]))
        ]
        chosen.extend(sid for sid in found[:2] if sid not in chosen)
    chosen.extend(
        sid
        for sid, r in sorted(val.items())
        if not json.loads(r["relations_json"]) and sid not in chosen and len(chosen) < 8
    )
    cohort = {sid: val[sid] for sid in chosen}
    if not cohort:
        raise ValueError("No validation windows")
    identity = {
        "source_sha256": sha256(Path(__file__)),
        "test_reference": prov,
        "development_sha256": sha256(args.development),
        "validation_ids": sorted(val),
        "relation_validation_ids": chosen,
        "dev_ids": sorted(dev),
        "ner_selected_by_validation": ner.__name__,
        "model_revision": config["primary_revision"],
    }
    atomic_json(out / "protocol.json", identity)
    model = inference_settings(Path.cwd(), config["primary_model"], out / "cache", config)
    if model.metadata["revision"] != config["primary_revision"]:
        raise ValueError("Model revision differs from protocol")
    counters = Counter()

    def compare(rows, use_cached):
        arms = {k: {} for k in ("previous_verified", "two_stage_raw", "two_stage_verified")}
        for sid, row in rows.items():
            entries = (
                json.loads(cached[sid]["entities_json"])
                if use_cached
                else load_ner(row, model, schema, counters)
            )
            previous = hybrid_ner(row["text"], entries, dictionary)
            candidate = ner(row["text"], entries, dictionary)
            _, old = classify(model, previous, counters)
            raw, verified = multilabel(model, candidate, counters)
            for label, pred in zip(arms, (old, raw, verified), strict=True):
                arms[label][sid] = pred.row()
            print(
                ("validation" if use_cached else "test"),
                len(arms["previous_verified"]),
                "/",
                len(rows),
                flush=True,
            )
        return arms

    validation = compare(cohort, True)
    scores = {}
    for label, predictions in validation.items():
        score = metrics(cohort, predictions, schema)
        result.extend(records("validation", label, score, ("RE",)))
        scores[label] = score["RE"]["micro"]["f1"]
    selected = max(scores, key=scores.get)  # Preserve the previous arm on a tie.
    atomic_json(
        out / "selection_lock.json",
        {
            "ner_el": ner.__name__,
            "relation": selected,
            "validation_re_f1": scores,
            "validation_ner_el_mean_f1": ner_scores,
            "test_sha256": prov["sha256"],
        },
    )
    tested = compare(test, False)
    for label, predictions in tested.items():
        result.extend(
            records("independent_test", label, metrics(test, predictions, schema), ("NER", "EL", "RE"))
        )
    write_table(out / "metrics.csv", result)
    atomic_json(out / "private_predictions.json", tested)
    atomic_json(
        out / "audit.json", {"counts": dict(counters), "model": model.metadata, "options": model.options}
    )
    print("finished", selected, ner.__name__)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("test", "development", "development-sources", "cached", "catalogue", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())
