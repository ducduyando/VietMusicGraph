"""Mention- and entity-level scoring for NER, entity linking and focus relation extraction.

Reference and prediction rows use the career annotation CSV layout: `entities_json` spans with
`id`, `start`, `end`, `text` and `type`; `links_json` with `entity` and `target`; and
`relations_json` with `type`, `source` and `target`. Reference rows may also carry
`clusters_json`, which groups mentions of one real-world entity.
"""

from collections import Counter
import json

from vietmusicgraph.preprocessing.normalize import match_key

FOCUS = ("WROTE_EXCLUSIVELY_FOR", "PERFORMED_WITH", "MANAGED_BY", "COACHED_BY")
SYMMETRIC = {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"}
UNLINKED = {"", "NIL", "UNRESOLVED", None}


def rates(tp, fp, fn):
    return {
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
    }


def _parse(row):
    spans = {item["id"]: item for item in json.loads(row["entities_json"])}
    links = {item["entity"]: item["target"] for item in json.loads(row.get("links_json") or "[]")}
    relations = [r for r in json.loads(row.get("relations_json") or "[]") if r["type"] in FOCUS]
    return spans, links, relations


def _clusters(row, spans, links):
    """Map each reference mention ID to a cluster key."""
    if row.get("clusters_json"):
        result = {}
        for index, cluster in enumerate(json.loads(row["clusters_json"])):
            target = cluster.get("target")
            key = ("id", target) if target not in UNLINKED else ("cluster", index)
            for member in cluster["members"]:
                result[member] = key
        return result
    result = {}
    for ident, span in spans.items():
        target = links.get(ident)
        result[ident] = ("id", target) if target not in UNLINKED else ("surface", match_key(span["text"]))
    return result


def _tally(counter, kind, expected, observed):
    for label, items in (
        ("tp", expected & observed),
        ("fp", observed - expected),
        ("fn", expected - observed),
    ):
        counter.update((kind(item), label) for item in items)


def _summary(counter, kinds):
    per_type = {}
    for kind in kinds:
        values = {label: counter[kind, label] for label in ("tp", "fp", "fn")}
        per_type[kind] = {**values, "support": values["tp"] + values["fn"], **rates(**values)}
    pooled = {label: sum(v[label] for v in per_type.values()) for label in ("tp", "fp", "fn")}
    return {"micro": {**pooled, **rates(**pooled)}, "per_type": per_type}


def score(reference, predictions, entity_types, focus=FOCUS):
    """Return NER, EL, RE_MENTION and RE_ENTITY results over shared sample IDs."""
    if set(reference) != set(predictions):
        raise ValueError("reference and predictions must cover the same samples")
    counts = {task: Counter() for task in ("NER", "EL", "RE_MENTION", "RE_ENTITY")}
    for sample, gold_row in reference.items():
        gold_spans, gold_links, gold_rel = _parse(gold_row)
        pred_spans, pred_links, pred_rel = _parse(predictions[sample])
        gold_relations = [r for r in gold_rel if r["type"] in focus]
        pred_relations = [r for r in pred_rel if r["type"] in focus]

        def mention(span):
            return span["type"], span["start"], span["end"]

        _tally(
            counts["NER"],
            lambda item: item[0],
            {mention(s) for s in gold_spans.values()},
            {mention(s) for s in pred_spans.values()},
        )
        linked_gold = {
            (*mention(gold_spans[e]), t)
            for e, t in gold_links.items()
            if t not in UNLINKED and e in gold_spans
        }
        unresolved = {
            mention(gold_spans[e]) for e, t in gold_links.items() if t in UNLINKED and e in gold_spans
        }
        linked_pred = {
            (*mention(pred_spans[e]), t)
            for e, t in pred_links.items()
            if t not in UNLINKED and e in pred_spans and mention(pred_spans[e]) not in unresolved
        }
        _tally(counts["EL"], lambda item: item[0], linked_gold, linked_pred)

        def mention_relations(spans, relations):
            out = set()
            for r in relations:
                left, right = mention(spans[r["source"]]), mention(spans[r["target"]])
                if r["type"] in SYMMETRIC:
                    left, right = sorted((left, right))
                out.add((r["type"], left, right))
            return out

        _tally(
            counts["RE_MENTION"],
            lambda item: item[0],
            mention_relations(gold_spans, gold_relations),
            mention_relations(pred_spans, pred_relations),
        )

        cluster_of = _clusters(gold_row, gold_spans, gold_links)
        gold_positions = [(s["start"], s["end"], cluster_of[i]) for i, s in gold_spans.items()]
        cluster_ids = {key for key in cluster_of.values() if key[0] == "id"}

        def identity(ident, spans, links, *, gold):
            if gold:
                return cluster_of[ident]
            span = spans[ident]
            best, overlap = None, 0
            for start, end, key in gold_positions:
                size = min(end, span["end"]) - max(start, span["start"])
                if size > overlap:
                    best, overlap = key, size
            if best is not None:
                return best
            target = links.get(ident)
            if target not in UNLINKED and ("id", target) in cluster_ids:
                return ("id", target)
            return ("surface", match_key(span["text"]))

        def entity_relations(spans, links, relations, *, gold):
            out = set()
            for r in relations:
                left = identity(r["source"], spans, links, gold=gold)
                right = identity(r["target"], spans, links, gold=gold)
                if left == right:
                    continue
                if r["type"] in SYMMETRIC:
                    left, right = sorted((left, right))
                out.add((r["type"], left, right))
            return out

        _tally(
            counts["RE_ENTITY"],
            lambda item: item[0],
            entity_relations(gold_spans, gold_links, gold_relations, gold=True),
            entity_relations(pred_spans, pred_links, pred_relations, gold=False),
        )
    return {
        "samples": len(reference),
        "NER": _summary(counts["NER"], entity_types),
        "EL": _summary(counts["EL"], entity_types),
        "RE_MENTION": _summary(counts["RE_MENTION"], focus),
        "RE_ENTITY": _summary(counts["RE_ENTITY"], focus),
    }


def oracle_rows(reference):
    """Prediction rows that copy reference entities and links but carry no relations."""
    return {
        sample: {
            "entities_json": row["entities_json"],
            "links_json": row["links_json"],
            "relations_json": "[]",
        }
        for sample, row in reference.items()
    }


def flatten(result, split, arm):
    for task in ("NER", "EL", "RE_MENTION", "RE_ENTITY"):
        values = result[task]
        yield {"split": split, "arm": arm, "task": task, "label": "micro", "support": "", **values["micro"]}
        for label, entry in values["per_type"].items():
            yield {"split": split, "arm": arm, "task": task, "label": label, **entry}
