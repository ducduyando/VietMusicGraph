"""Frozen held-out remediation using the existing Vietnamese model and evidence rules."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

import yaml

from compare_career_ai import Predictions, entity_relation_metrics, unscoped
from evaluate_career_gold import annotations, evaluate, load_rows
from run_career_heldout import TOPIC, array_schema, response
from score_career_heldout import apply_existing_text_validators, apply_new_re, catalogue_audit, cloned
from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings
from vietmusicgraph.knowledge_graph.career_evidence import artist_relations, clauses, management_mentions

RELATION_LABELS = {
    "WROTE_EXCLUSIVELY_FOR": "Người viết → người được viết riêng. Cần từ khóa dành riêng/độc quyền; không suy từ việc hát bài.",
    "PERFORMED_WITH": "Hai người thực sự cùng trình diễn trên cùng tiết mục; không suy từ cùng chương trình hoặc cùng sáng tác.",
    "MANAGED_BY": "Nghệ sĩ → công ty quản lý. Cần vai trò quản lý rõ, không suy từ hãng đĩa hay công ty sản xuất.",
    "COACHED_BY": "Thí sinh hoặc học trò → người trực tiếp huấn luyện; không suy từ việc cùng dự thi.",
    "MEMBER_OF": "Nghệ sĩ → nhóm có tư cách thành viên; không suy từ hợp tác nhất thời.",
    "CO_FOUNDED_GROUP_WITH": "Hai người cùng sáng lập một nhóm; không suy từ cùng là thành viên.",
    "SIGNED_TO_LABEL": "Nghệ sĩ → hãng đĩa được ghi rõ; không suy từ công ty quản lý.",
}
PROMPT = (
    "Trích xuất quan hệ có chứng cứ trực tiếp. Các thực thể có ID và vị trí trong đoạn. "
    "Chỉ chọn cặp ID được cung cấp, đúng loại và đúng chiều. Sao chép nguyên văn một đoạn chứng cứ liên tục "
    "chứa cả hai tên; không sửa chính tả và không ghép câu. Bỏ qua tin đồn, phủ định và các suy diễn. "
    "Nếu không có quan hệ phù hợp, trả danh sách rỗng."
)
SYMMETRIC = {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"}


def restored_spans(items, text, kinds):
    """Recover case, spacing and dash variants without changing source offsets."""
    for item in items:
        if not isinstance(item, dict) or item.get("type") not in kinds:
            continue
        surface = item.get("text")
        if not isinstance(surface, str) or not surface.strip():
            continue
        surface = surface.strip().strip('“”"«»').strip()
        if not surface:
            continue
        tokens = re.findall(r"\s+|[-–—]|[^\s–—-]+", surface)
        pattern = "".join(
            r"\s+" if token.isspace() else "[-–—]" if token in "-–—" else re.escape(token) for token in tokens
        )
        for match in re.finditer(r"(?<!\w)" + pattern + r"(?!\w)", text, re.IGNORECASE):
            yield match.start(), match.end(), item["type"]


def enhance(base, items, schema):
    result = cloned(base)
    for start, end, kind in restored_spans(items, result.text, schema["entities"]):
        result.mention(start, end, kind)
    for span in result.dictionary.spans(result.text):
        if not span["type"] or not span["entity_id"]:
            continue
        start, end = span["start"], span["end"]
        if any(start < r["end"] and r["start"] < end for r in result.entities.values()):
            continue
        result.mention(start, end, span["type"])
    context = set(result.links.values())
    for mention in result.entities.values():
        if mention["id"] not in result.links:
            target, _, method = result.dictionary.resolve(
                mention["text"], mention["type"], context=context, fuzzy=False
            )
            if target and method == "two_context_neighbors":
                result.links[mention["id"]] = target
    return result


def allowed_endpoints(entities, schema):
    eligible = []
    for left in entities:
        for right in entities:
            if left["id"] == right["id"]:
                continue
            predicates = []
            for kind in TOPIC:
                types, target = schema["relations"][kind]
                if (
                    left["type"] in types
                    and right["type"] == target
                    and (kind not in SYMMETRIC or left["id"] < right["id"])
                ):
                    predicates.append(kind)
            if predicates:
                eligible.append([left["id"], right["id"], predicates])
    return eligible


def relation_response(model, entities, text, schema):
    pairs = allowed_endpoints(entities, schema)
    if not pairs:
        return {"status": "no_schema_pairs", "items": []}
    ids = [e["id"] for e in entities]
    output = array_schema(
        "relations",
        {
            "type": {"enum": list(TOPIC)},
            "source": {"enum": ids},
            "target": {"enum": ids},
            "evidence": {"type": "string"},
        },
    )
    inputs = {
        "relations": RELATION_LABELS,
        "text": text,
        "mentions": entities,
        "endpoint_types": {kind: schema["relations"][kind] for kind in TOPIC},
    }
    return response(model, PROMPT + "\n" + json.dumps(inputs, ensure_ascii=False), output, "relations")


def structured_relations(prediction, entities, answer, schema, counters):
    by_id = {m["id"]: m for m in entities}
    pairs = {(a, b, k) for a, b, kinds in allowed_endpoints(entities, schema) for k in kinds}
    for item in answer["items"]:
        if not isinstance(item, dict):
            counters["malformed_item"] += 1
            continue
        a, b, kind, quote = (item.get(k) for k in ("source", "target", "type", "evidence"))
        if not all(isinstance(v, str) for v in (a, b, kind, quote)):
            counters["malformed_item"] += 1
            continue
        if (a, b, kind) not in pairs:
            if kind in SYMMETRIC and (b, a, kind) in pairs:
                a, b = b, a
            else:
                counters["schema_or_direction"] += 1
                continue
        start = prediction.text.find(quote)
        if not quote or start < 0 or prediction.text.count(quote) != 1:
            counters["quote_not_unique_in_source"] += 1
            continue
        if not all(start <= by_id[i]["start"] < by_id[i]["end"] <= start + len(quote) for i in (a, b)):
            counters["quote_does_not_bind_both_spans"] += 1
            continue
        prediction.relate(kind, a, b)
        counters["retained_schema_and_span"] += 1


def explicit_rules(prediction, window, schema):
    apply_existing_text_validators(prediction, window, schema)
    for start, end, clause in clauses(prediction.text):
        found = [r for r in prediction.entities.values() if start <= r["start"] < r["end"] <= end]
        artists = [
            {**r, "entity_id": r["id"], "start": r["start"] - start, "end": r["end"] - start}
            for r in sorted(found, key=lambda r: (r["start"], r["end"]))
            if r["type"] == "Artist"
        ]
        for a, kind, b, _ in artist_relations(clause, artists):
            prediction.relate(kind, a, b)
        for a, surface, _ in management_mentions(clause, artists):
            matches = [
                r["id"]
                for r in found
                if r["type"] == "Organization" and r["text"].casefold() == surface.casefold()
            ]
            if len(matches) == 1:
                prediction.relate("MANAGED_BY", a, matches[0])


def counts_metrics(gold, arms, schema):
    rows = []
    for arm, observed in arms.items():
        mention = evaluate(unscoped(gold), unscoped(observed), schema)["tasks"]
        linked = entity_relation_metrics(gold, observed, schema)["tasks"]
        for matching, tasks in (("mention", mention), ("linked_entity_or_surface", linked)):
            for task, scores in tasks.items():
                for name, metrics in {"micro": scores["micro"], **scores["per_type"]}.items():
                    rows.append({"arm": arm, "matching": matching, "task": task, "label": name, **metrics})
    return rows


def audit_misses(gold_row, pred_row, schema, dictionary):
    truth, gold_links = annotations(gold_row, "reference", gold_row["text"], schema)
    pred, _ = annotations(pred_row, "prediction", gold_row["text"], schema)
    result = Counter()
    entities = {(i[1], i[2], i[3]) for i in pred["NER"]}
    for _, start, end, kind in truth["NER"] - pred["NER"]:
        if any(s == start and e == end for s, e, _ in entities):
            result["ner_exact_boundary_wrong_type"] += 1
        elif any(s < end and start < e and k == kind for s, e, k in entities):
            result["ner_overlapping_boundary_same_type"] += 1
        else:
            result["ner_missing_or_other_type_and_boundary"] += 1
    for _, span, target in truth["EL"] - pred["EL"]:
        if span not in entities:
            result["el_missing_exact_mention"] += 1
            continue
        start, end, kind = span
        found, _, method = dictionary.resolve(gold_row["text"][start:end], kind, fuzzy=False)
        result[f"el_{'target_mismatch' if found and found != target else method}"] += 1
    result["gold_unresolved_links"] = sum(v == "UNRESOLVED" for v in gold_links.values())
    return result


def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    src, dev = args.heldout / "codex_reference.csv", args.development / "codex_reference.csv"
    gold, development = load_rows(src), load_rows(dev)
    development_sources = load_rows(args.development_sources)
    if set(development_sources) != set(development) or any(
        development_sources[k]["text"] != development[k]["text"] for k in development
    ):
        raise ValueError("Development source sample differs from annotations")
    graph = args.history / "snapshots/G2/preview.json"
    windows_path = args.history / "topic_extraction_windows.jsonl"
    windows = {
        w["chunk_id"]: w for w in map(json.loads, windows_path.read_text(encoding="utf8").splitlines())
    }
    for dataset, file in ((args.heldout, src), (args.development, dev)):
        if sha256(file) != read_json(dataset / "reference_manifest.json")["reference_sha256"]:
            raise ValueError("Reference checksum mismatch")
    if set(gold) & set(development) or {r["text"] for r in gold.values()} & {
        r["text"] for r in development.values()
    }:
        raise ValueError("Development and test overlap at passage level")
    dictionary = Dictionary(read_json(graph))
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    config = yaml.safe_load(Path("configs/corpus_model.yaml").read_text(encoding="utf8"))
    config.update(context_tokens=4096, generation_tokens=1100, timeout_seconds=150)
    protocol = {
        "code_sha256": sha256(Path(__file__)),
        "schema_sha256": sha256(Path("configs/graph_schema.yaml")),
        "test_sha256": sha256(src),
        "development_sha256": sha256(dev),
        "dictionary_sha256": sha256(graph),
        "window_source_sha256": sha256(windows_path),
        "source_overlap_revisions": len(
            {windows[k]["source_url"] for k in gold}
            & {development_sources[k]["source_url"] for k in development}
        ),
        "sample_counts": {"heldout": len(gold), "development": len(development)},
        "design": "fixed arms; no held-out tuning; existing AI reference unchanged",
        "prompt": PROMPT,
        "predicate_definitions": RELATION_LABELS,
        "model_revision": config["primary_revision"],
    }
    manifest = args.output / "protocol.json"
    if manifest.exists() and read_json(manifest) != protocol:
        raise ValueError("Use a new run directory for changed protocol")
    atomic_json(manifest, protocol)
    model = inference_settings(Path.cwd(), config["primary_model"], args.output / "cache", config)
    if model.metadata["revision"] != config["primary_revision"]:
        raise ValueError("Unexpected model revision")
    arms = {
        key: {}
        for key in (
            "cached_separate_slm",
            "normalized_dictionary_ner_el",
            "relation_specific_slm",
            "explicit_rules",
            "hybrid",
            "reference_endpoints_slm",
        )
    }
    diagnostics = Counter()
    for sid, row in gold.items():
        w, text = windows[sid], row["text"]
        if w["text"] != text:
            raise ValueError("Reference passage does not match frozen source window")
        old = read_json(args.heldout / "checkpoints" / (sid + ".json"))
        baseline = Predictions(text, dictionary)
        apply_new_re(baseline, old["detected_entities"], old["re"], schema, w)
        ner = Predictions(text, dictionary)
        for m in old["detected_entities"]:
            ner.mention(m["start"], m["end"], m["type"])
        diagnostics.update(audit_misses(row, ner.row(), schema, dictionary))
        improved = enhance(ner, old["ner"]["items"], schema)
        relations = cloned(improved)
        rules = cloned(improved)
        oracle = Predictions(text, dictionary)
        for m in json.loads(row["entities_json"]):
            oracle.mention(m["start"], m["end"], m["type"])
        for name, prediction in (("detected", relations), ("reference", oracle)):
            cache = args.output / "checkpoints" / (sid + "-" + name + ".json")
            if cache.exists():
                answer = read_json(cache)
            else:
                answer = relation_response(model, list(prediction.entities.values()), text, schema)
                atomic_json(cache, answer)
            diagnostics[f"{name}:{answer['status']}"] += 1
            c = Counter()
            structured_relations(prediction, list(prediction.entities.values()), answer, schema, c)
            diagnostics.update({f"{name}:{k}": v for k, v in c.items()})
        explicit_rules(rules, w, schema)
        hybrid = cloned(relations)
        hybrid.relations.update(rules.relations)
        arms["cached_separate_slm"][sid] = baseline.row()
        arms["normalized_dictionary_ner_el"][sid] = improved.row()
        for name, prediction in (
            ("relation_specific_slm", relations),
            ("explicit_rules", rules),
            ("hybrid", hybrid),
            ("reference_endpoints_slm", oracle),
        ):
            arms[name][sid] = prediction.row()
        print(f"{len(arms['hybrid'])}/{len(gold)}", flush=True)
    rows = counts_metrics(gold, arms, schema)
    write_table(args.output / "metrics.csv", rows)
    atomic_json(args.output / "predictions.json", arms)
    atomic_json(
        args.output / "audit.json",
        {
            "counts": dict(diagnostics),
            "dictionary": catalogue_audit(dictionary),
            "model": model.metadata,
            "options": model.options,
        },
    )
    print(json.dumps([r for r in rows if r["label"] == "micro"], ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("heldout", "development", "development-sources", "history", "output"):
        cli.add_argument("--" + field, type=Path, required=True)
    run(cli.parse_args())
