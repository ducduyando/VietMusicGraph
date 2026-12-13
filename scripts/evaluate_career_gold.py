"""Score reviewed Gold Evaluation CSV against a separate prediction CSV."""

import argparse
from collections import Counter
import csv
from datetime import date
import json
from pathlib import Path

import yaml


def load_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = {}
        for row in csv.DictReader(handle):
            sample = row["sample_id"].strip()
            if not sample or sample in rows:
                raise ValueError(f"{path}: empty or duplicate sample_id {sample!r}")
            rows[sample] = row
        return rows


def annotations(row, sample, text, schema):
    def items(field):
        value = json.loads(row[field])
        if not isinstance(value, list):
            raise ValueError(f"{sample}: {field} must be a JSON array")
        return value

    spans = {}
    for item in items("entities_json"):
        key = item["start"], item["end"], item["type"]
        start, end, kind = key
        if (
            not item["id"]
            or item["id"] in spans
            or key in spans.values()
            or type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= len(text)
            or text[start:end] != item["text"]
            or kind not in schema["entities"]
        ):
            raise ValueError(f"{sample}: invalid or duplicate span {item!r}")
        spans[item["id"]] = key
    links = {}
    for item in items("links_json"):
        span, target = spans[item["entity"]], item["target"]
        if span in links or not isinstance(target, str) or not target.strip():
            raise ValueError(f"{sample}: invalid or duplicate entity link")
        links[span] = target
    relations = set()
    for item in items("relations_json"):
        source, target = spans[item["source"]], spans[item["target"]]
        kind = item["type"]
        source_kinds, target_kind = schema["relations"][kind]
        if source[2] not in source_kinds or target[2] != target_kind:
            raise ValueError(f"{sample}: invalid endpoints for {kind}")
        if kind in {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"}:
            source, target = sorted((source, target))
        scope, event = item.get("scope", ""), item.get("event", "")
        if not isinstance(scope, str) or not isinstance(event, str):
            raise ValueError(f"{sample}: scope and event must be strings")
        key = (kind, source, target, scope.strip(), event.strip())
        if key in relations:
            raise ValueError(f"{sample}: duplicate relation")
        relations.add(key)
    return {
        "NER": {(span[2], *span) for span in spans.values()},
        "EL": {(span[2], span, target) for span, target in links.items() if target != "UNRESOLVED"},
        "RE": relations,
    }, links


def rates(tp, fp, fn):
    return {
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
    }


def evaluate(gold, predictions, schema):
    if not gold or set(gold) != set(predictions):
        raise ValueError("Gold and prediction files must contain the same nonempty sample_id set")
    counts = {task: Counter() for task in ("NER", "EL", "RE")}
    unresolved_count = 0
    for sample, row in gold.items():
        if (
            row["review_status"] != "COMPLETE"
            or not row["reviewer"].strip()
            or not row["reviewed_at"].strip()
        ):
            raise ValueError(f"{sample}: gold review is incomplete")
        date.fromisoformat(row["reviewed_at"])
        expected, gold_links = annotations(row, sample, row["text"], schema)
        observed, _ = annotations(predictions[sample], sample, row["text"], schema)
        if set(gold_links) != {entry[1:] for entry in expected["NER"]}:
            raise ValueError(
                f"{sample}: each gold span requires a linking decision including NIL or UNRESOLVED"
            )
        unresolved = {span for span, target in gold_links.items() if target == "UNRESOLVED"}
        unresolved_count += len(unresolved)
        observed["EL"] = {entry for entry in observed["EL"] if entry[1] not in unresolved}
        negative = row["is_negative"].strip().lower()
        topic_relations = {
            "WROTE_EXCLUSIVELY_FOR",
            "PERFORMED_WITH",
            "CO_FOUNDED_GROUP_WITH",
            "MEMBER_OF",
            "MANAGED_BY",
            "SIGNED_TO_LABEL",
            "COACHED_BY",
        }
        has_topic_relation = any(entry[0] in topic_relations for entry in expected["RE"])
        if negative not in {"true", "false"} or (negative == "true") == has_topic_relation:
            raise ValueError(f"{sample}: inconsistent is_negative and relations_json")
        for task, totals in counts.items():
            for label, items in (
                ("tp", expected[task] & observed[task]),
                ("fp", observed[task] - expected[task]),
                ("fn", expected[task] - observed[task]),
            ):
                totals.update((entry[0], label) for entry in items)
    result = {"samples": len(gold), "unresolved_gold_links_excluded": unresolved_count, "tasks": {}}
    for task, totals in counts.items():
        types = schema["relations"] if task == "RE" else schema["entities"]
        per_type = {}
        active = []
        for kind in types:
            n = {label: totals[kind, label] for label in ("tp", "fp", "fn")}
            per_type[kind] = {**n, "support": n["tp"] + n["fn"], **rates(**n)}
            if any(n.values()):
                active.append(per_type[kind])
        pooled = {label: sum(totals[kind, label] for kind in types) for label in ("tp", "fp", "fn")}
        result["tasks"][task] = {
            "micro": {**pooled, **rates(**pooled)},
            "macro": {
                metric: sum(row[metric] for row in active) / len(active) if active else None
                for metric in ("precision", "recall", "f1")
            },
            "macro_active_types": len(active),
            "per_type": per_type,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gold", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.gold.resolve() == args.predictions.resolve():
        parser.error("Use separate gold and prediction files")
    schema_path = Path(__file__).resolve().parents[1] / "configs/graph_schema.yaml"
    try:
        schema = yaml.safe_load(schema_path.read_text(encoding="utf-8"))
        result = evaluate(load_rows(args.gold), load_rows(args.predictions), schema)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
