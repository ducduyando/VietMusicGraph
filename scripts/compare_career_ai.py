"""Replay the frozen career sample across rule, cached Qwen, and validated hybrid paths."""

from collections import Counter
import csv
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re

import yaml

from evaluate_career_gold import annotations, evaluate, load_rows, rates
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.knowledge_graph.career_evidence import (
    artist_relations,
    clauses,
    management_mentions,
    performance_credits,
)
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.workflows.career_inference import PROMPT, SCHEMA, _hints, validate_proposal


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def cached_response(row, names, identity, caches, state):
    config = identity["configuration"]
    options = state.get("generation_options", identity["options"])
    prompt = (
        PROMPT + "\n" + json.dumps({"hints": _hints(row, names), "passage": row["text"]}, ensure_ascii=False)
    )
    if options["num_predict"] == 896:
        prompt += "\nReturn compact JSON. Leave entities empty. Include at most two supported relations."
    request = {
        "model": config["primary_model"],
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": options,
        "keep_alive": "2m",
        "format": SCHEMA,
    }
    if config["primary_model"] in config.get("disable_thinking", []):
        request["think"] = False
    key = sha256(
        json.dumps({**identity["model"], "request": request}, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    for cache in caches:
        path = cache / (key + ".json")
        if path.exists():
            return json.loads(read_json(path)["text"])
    return None


class Predictions:
    def __init__(self, text, dictionary):
        self.text = text
        self.dictionary = dictionary
        self.entities = {}
        self.links = {}
        self.relations = set()

    def mention(self, start, end, kind):
        key = start, end, kind
        if key not in self.entities:
            surface = self.text[start:end]
            self.entities[key] = {
                "id": f"e{len(self.entities) + 1}",
                "type": kind,
                "start": start,
                "end": end,
                "text": surface,
            }
            target = self.dictionary.resolve(surface, kind, fuzzy=False)[0]
            if target:
                self.links[self.entities[key]["id"]] = target
        return self.entities[key]["id"]

    def find(self, surface, kind, bounds=None, insensitive=False):
        if not isinstance(surface, str) or not surface.strip():
            return []
        start, end = bounds or (0, len(self.text))
        pattern = r"(?<!\w)" + re.escape(surface) + r"(?!\w)"
        return [
            self.mention(start + m.start(), start + m.end(), kind)
            for m in re.finditer(pattern, self.text[start:end], re.I if insensitive else 0)
        ]

    def relate(self, kind, left, right, scope="", event=""):
        if left != right:
            if kind in {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"}:
                left, right = sorted((left, right))
            self.relations.add((kind, left, right, scope, event))

    def row(self):
        return {
            "entities_json": json.dumps(list(self.entities.values()), ensure_ascii=False),
            "links_json": json.dumps(
                [{"entity": k, "target": v} for k, v in self.links.items()], ensure_ascii=False
            ),
            "relations_json": json.dumps(
                [
                    {"type": kind, "source": left, "target": right, "scope": scope, "event": event}
                    for kind, left, right, scope, event in sorted(self.relations)
                ],
                ensure_ascii=False,
            ),
        }


def apply_rules(output, dictionary):
    for span in dictionary.spans(output.text):
        if span["type"] is not None:
            output.mention(span["start"], span["end"], span["type"])
    for start, end, clause in clauses(output.text):
        artists = [
            span for span in dictionary.spans(clause) if span["type"] == "Artist" and span["entity_id"]
        ]
        by_id = {}
        for span in artists:
            by_id.setdefault(
                span["entity_id"], output.mention(start + span["start"], start + span["end"], "Artist")
            )
        for a, kind, b, _ in artist_relations(clause, artists):
            output.relate(kind, by_id[a], by_id[b])
        for title, performers in performance_credits(clause, artists):
            for a, b in combinations(performers, 2):
                output.relate("PERFORMED_WITH", by_id[a], by_id[b], title)
        for a, organization, attrs in management_mentions(clause, artists):
            targets = output.find(organization, "Organization", (start, end))
            if len(targets) == 1:
                output.relate("MANAGED_BY", by_id[a], targets[0], event=attrs["event_type"])


def apply_slm(output, payload, schema):
    for entity in payload.get("entities", []):
        if isinstance(entity, dict) and entity.get("type") in schema["entities"]:
            output.find(entity.get("name"), entity["type"], insensitive=True)
    for relation in payload.get("relations", []):
        if (
            not isinstance(relation, dict)
            or relation.get("predicate")
            not in SCHEMA["properties"]["relations"]["items"]["properties"]["predicate"]["enum"]
        ):
            continue
        kind = relation["predicate"]
        source_kinds, target_kind = schema["relations"][kind]
        quote = relation.get("evidence")
        offset = output.text.find(quote) if isinstance(quote, str) and quote else -1
        bounds = (offset, offset + len(quote)) if offset >= 0 else None
        left = output.find(relation.get("subject"), source_kinds[0], bounds, insensitive=True)
        right = output.find(relation.get("object"), target_kind, bounds, insensitive=True)
        if left and right:
            output.relate(kind, left[0], right[0], event=str(relation.get("event", "")))


def apply_validated(output, row, state, dictionary, schema):
    local = {**row, "start": 0}
    for proposal in state.get("proposals", []):
        source_proposal = {**proposal, "document_start": proposal["document_start"] - row["start"]}
        candidate, _ = validate_proposal(source_proposal, local, dictionary, output.text)
        if not candidate:
            continue
        (_, kind, _, _), attrs, start, end, _ = candidate
        source_kinds, target_kind = schema["relations"][kind]
        left = output.find(proposal["subject"], source_kinds[0], (start, end))
        right = output.find(proposal["object"], target_kind, (start, end))
        if left and right:
            output.relate(
                kind, left[0], right[0], attrs.get("rendition_title", ""), attrs.get("event_type", "")
            )


def unscoped(rows):
    result = {}
    for k, r in rows.items():
        relations = {}
        for edge in json.loads(r["relations_json"]):
            key = edge["type"], edge["source"], edge["target"]
            relations[key] = {name: edge[name] for name in ("type", "source", "target")}
        result[k] = {**r, "relations_json": json.dumps(list(relations.values()), ensure_ascii=False)}
    return result


def entity_relation_metrics(gold, predictions, schema):
    """Compare document-level triples after collapsing mentions of the same linked endpoint."""
    counts = Counter()
    for sample, expected in gold.items():

        def facts(row):
            spans = {x["id"]: x for x in json.loads(row["entities_json"])}
            links = {x["entity"]: x["target"] for x in json.loads(row["links_json"])}
            triples = set()
            for edge in json.loads(row["relations_json"]):
                kind = edge["type"]
                pair = []
                for side in ("source", "target"):
                    entity = edge[side]
                    mention = spans[entity]
                    link = links.get(entity)
                    identity = (
                        link if link and link not in {"NIL", "UNRESOLVED"} else match_key(mention["text"])
                    )
                    pair.append((mention["type"], identity))
                if kind in {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"}:
                    pair.sort()
                triples.add((kind, *pair))
            return triples

        a, b = facts(expected), facts(predictions[sample])
        for label, items in (("tp", a & b), ("fp", b - a), ("fn", a - b)):
            counts.update((t[0], label) for t in items)
    fields = ("tp", "fp", "fn")
    per_type = {}
    active = []
    for kind in schema["relations"]:
        values = {k: counts[kind, k] for k in fields}
        per_type[kind] = {**values, "support": values["tp"] + values["fn"], **rates(**values)}
        if any(values.values()):
            active.append(per_type[kind])
    pooled = {k: sum(row[k] for row in per_type.values()) for k in fields}
    return {
        "samples": len(gold),
        "tasks": {
            "RE": {
                "micro": {**pooled, **rates(**pooled)},
                "macro": {
                    k: (sum(r[k] for r in active) / len(active) if active else None)
                    for k in ("precision", "recall", "f1")
                },
                "macro_active_types": len(active),
                "per_type": per_type,
            },
        },
    }


def error_rows(expected, observed, schema, name):
    for sample, row in expected.items():
        gold, links = annotations(row, sample, row["text"], schema)
        pred, _ = annotations(observed[sample], sample, row["text"], schema)
        ignored = {span for span, target in links.items() if target == "UNRESOLVED"}
        pred["EL"] = {item for item in pred["EL"] if item[1] not in ignored}
        for task in gold:
            for outcome, items in (
                ("false_positive", pred[task] - gold[task]),
                ("false_negative", gold[task] - pred[task]),
            ):
                for item in sorted(items):
                    yield {
                        "pipeline": name,
                        "sample_id": sample,
                        "task": task,
                        "outcome": outcome,
                        "type": item[0],
                        "detail": json.dumps(item[1:], ensure_ascii=False),
                    }


def write_rows(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    out = Path("results/career-ai-evaluation")
    gold_path = out / "codex_reference.csv"
    reference = read_json(out / "reference_manifest.json")
    if digest(gold_path) != reference["reference_sha256"]:
        raise ValueError("Frozen reference hash mismatch")
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    history = Path("results/career-relations-expanded-history")
    inference = history / "topic_inference"
    preview = read_json(history / "snapshots/G2/preview.json")
    dictionary = Dictionary(preview)
    names = {node["id"]: node["name"] for node in preview["nodes"]}
    identity = read_json(inference / "identity.json")
    caches = [inference / "responses", Path("results/career-relations-expanded/topic_inference/responses")]
    windows = {
        (w["document_id"], w["start"]): w
        for w in map(
            json.loads, (history / "topic_extraction_windows.jsonl").read_text(encoding="utf8").splitlines()
        )
    }
    gold = load_rows(gold_path)
    samples = load_rows(Path("results/career-gold-annotation/ner_re_annotation.csv"))
    methods = {name: {} for name in ("rule_based", "slm", "hybrid")}
    coverage = Counter()
    for sample, original in samples.items():
        w = windows[original["document_id"], int(original["offset_in_document"])]
        if gold[sample]["text"] != w["text"]:
            raise ValueError(f"{sample}: frozen text mismatch")
        filename = w["chunk_id"] + ".json"
        retry = inference / "retries" / filename
        state = read_json(retry if retry.is_file() else inference / "windows" / filename)
        if state["status"] == "returned":
            payload = cached_response(w, names, identity, caches, state)
            coverage["cached_model_response" if payload is not None else "missing_raw_cache"] += 1
        else:
            payload = None
            coverage[state["status"]] += 1
        rule, slm, hybrid = [Predictions(w["text"], dictionary) for _ in range(3)]
        apply_rules(rule, dictionary)
        if payload is not None:
            apply_slm(slm, payload, schema)
        else:
            coverage["no_raw_model_output"] += 1
        hybrid.entities = dict(rule.entities)
        hybrid.links = dict(rule.links)
        hybrid.relations = set(rule.relations)
        apply_validated(hybrid, w, state, dictionary, schema)
        for name, prediction in zip(methods, (rule, slm, hybrid), strict=True):
            methods[name][sample] = prediction.row()
    metrics = {}
    errors = []
    for name, predictions in methods.items():
        write_rows(
            out / (name + "_predictions.csv"),
            [{"sample_id": k, **r} for k, r in predictions.items()],
            ["sample_id", "entities_json", "links_json", "relations_json"],
        )
        metrics[name] = {
            "mention_triples": evaluate(unscoped(gold), unscoped(predictions), schema),
            "strict_scope_event": evaluate(gold, predictions, schema),
            "linked_entity_triples": entity_relation_metrics(gold, predictions, schema),
        }
        errors.extend(error_rows(unscoped(gold), unscoped(predictions), schema, name))
    write_json(out / "metrics.json", metrics)
    write_json(out / "coverage.json", {"samples": len(samples), **coverage})
    write_rows(out / "errors.csv", errors, ["pipeline", "sample_id", "task", "outcome", "type", "detail"])
    print(dict(coverage))


if __name__ == "__main__":
    main()
