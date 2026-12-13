"""Compare the historical adapters and separate-stage extraction on a frozen held-out set."""

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import yaml

from compare_career_ai import (
    Predictions,
    apply_rules,
    apply_slm,
    apply_validated,
    cached_response,
    digest,
    entity_relation_metrics,
    read_json,
    unscoped,
    write_json,
)
from evaluate_career_gold import evaluate, load_rows
from run_career_heldout import TOPIC
from vietmusicgraph.enrichment.music_extraction import Dictionary, key
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.semantic_evidence import semantic_issue
from vietmusicgraph.knowledge_graph.career_evidence import clauses
from vietmusicgraph.workflows.career_inference import validate_proposal


def cloned(base):
    output = Predictions(base.text, base.dictionary)
    output.entities = dict(base.entities)
    output.links = dict(base.links)
    output.relations = set(base.relations)
    return output


def endpoint_set(output, found):
    return {ent["id"]: (output.mention(ent["start"], ent["end"], ent["type"]), ent) for ent in found}


def apply_new_re(output, detections, response, schema, window, *, validate=False):
    ids = {e["id"]: (None, e) for e in detections} if validate else endpoint_set(output, detections)
    for fact in response["items"]:
        if not isinstance(fact, dict) or fact.get("type") not in TOPIC:
            continue
        a, b = fact.get("source"), fact.get("target")
        if not isinstance(a, str) or not isinstance(b, str) or a not in ids or b not in ids or a == b:
            continue
        left, subject = ids[a]
        right, target = ids[b]
        kind = fact["type"]
        allowed, required = schema["relations"][kind]
        if subject["type"] not in allowed or target["type"] != required:
            continue
        attrs = {}
        if validate:
            quote = fact.get("evidence")
            if not isinstance(quote, str) or not quote:
                continue
            start = output.text.find(quote)
            end = start + len(quote)
            if (
                start < 0
                or output.text.count(quote) != 1
                or not all(start <= item["start"] < item["end"] <= end for item in (subject, target))
            ):
                continue
            candidate, _ = validate_proposal(
                {
                    "predicate": kind,
                    "subject": subject["text"],
                    "object": target["text"],
                    "document_start": start,
                    "evidence": quote,
                },
                {**window, "start": 0},
                output.dictionary,
                output.text,
            )
            if not candidate:
                continue
            attrs = candidate[1]
            left = output.mention(subject["start"], subject["end"], subject["type"])
            right = output.mention(target["start"], target["end"], target["type"])
        output.relate(kind, left, right, attrs.get("rendition_title", ""), attrs.get("event_type", ""))


def apply_existing_text_validators(output, window, schema):
    """Score the repository's remaining text validators on already detected endpoints."""
    for start, end, clause in clauses(output.text):
        mentions = [m for m in output.entities.values() if start <= m["start"] < m["end"] <= end]
        for left in mentions:
            for right in mentions:
                if left["id"] == right["id"]:
                    continue
                for kind in ("MEMBER_OF", "SIGNED_TO_LABEL", "COACHED_BY"):
                    source_kinds, target_kind = schema["relations"][kind]
                    if left["type"] not in source_kinds or right["type"] != target_kind:
                        continue
                    if kind == "COACHED_BY":
                        if semantic_issue(clause, left["text"], kind, right["text"]) is None:
                            output.relate(kind, left["id"], right["id"])
                        continue
                    candidate, _ = validate_proposal(
                        {
                            "predicate": kind,
                            "subject": left["text"],
                            "object": right["text"],
                            "document_start": start,
                            "evidence": clause,
                        },
                        {**window, "start": 0},
                        output.dictionary,
                        output.text,
                    )
                    if candidate:
                        output.relate(kind, left["id"], right["id"], event=candidate[1].get("event_type", ""))


def index_rule_outputs(graph):
    """Index unchanged pre-SLM production outputs, including infobox and competition extraction."""
    methods = {
        "career_text",
        "article_text",
        "infobox",
        "wikipedia_structured_table",
        "wikipedia_structured_team_table",
        "derived_performance_credits",
    }
    indexes = defaultdict(list)
    for edge in graph["edges"]:
        if edge["relation"] not in TOPIC:
            continue
        for evidence in edge_evidence(edge):
            if evidence.get("attribution_method") in methods:
                indexes[evidence["source_url"]].append((edge, evidence))
    return indexes


def apply_rule_receipts(output, window, rule_outputs, *, revision_context=False):
    # Text RE requires passage evidence. The separate revision-context variant uses
    # the structured fields and tables available to the end-to-end graph builder.
    by_node = defaultdict(list)
    for span in output.entities.values():
        target = output.links.get(span["id"])
        if target:
            by_node[target].append(span)
    for edge, evidence in rule_outputs.get(window["source_url"], []):
        quote = evidence.get("evidence", "").strip()
        position = output.text.find(quote) if quote else -1
        if not revision_context and position < 0:
            continue
        first, second = by_node[edge["source"]], by_node[edge["target"]]
        if position >= 0:
            first = [r for r in first if position <= r["start"] and r["end"] <= position + len(quote)]
            second = [r for r in second if position <= r["start"] and r["end"] <= position + len(quote)]
        if first and second:
            output.relate(
                edge["relation"],
                first[0]["id"],
                second[0]["id"],
                edge.get("rendition_title") or edge.get("stage_scope") or "",
                edge.get("event_type", ""),
            )


def catalogue_audit(dictionary):
    report = Counter()
    report["nodes"] = len(dictionary.nodes)
    for identifiers in dictionary.names.values():
        by_type = Counter(dictionary.nodes[node]["type"] for node in identifiers)
        report["same_type_name_or_alias_collision"] += int(any(n > 1 for n in by_type.values()))
        report["cross_type_name_or_alias_collision"] += int(len(by_type) > 1)
    for node in dictionary.nodes.values():
        report["missing_name"] += int(not key(node["name"]))
    return dict(report)


def main():
    out = Path("results/career-heldout-evaluation")
    ref = read_json(out / "reference_manifest.json")
    if digest(out / "codex_reference.csv") != ref["reference_sha256"]:
        raise ValueError("Frozen held-out labels changed")
    gold = load_rows(out / "codex_reference.csv")
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    hist = Path("results/career-relations-expanded-history")
    dictionary = Dictionary(read_json(hist / "snapshots/G2/preview.json"))
    final = Dictionary(read_json(Path("results/career-relations-full-inference/snapshots/G2/preview.json")))
    graph = read_json(hist / "snapshots/G2/preview.json")
    receipts = index_rule_outputs(graph)
    names = {node["id"]: node["name"] for node in graph["nodes"]}
    infer = hist / "topic_inference"
    identity = read_json(infer / "identity.json")
    windows = {
        w["chunk_id"]: w
        for w in map(
            json.loads, (hist / "topic_extraction_windows.jsonl").read_text(encoding="utf8").splitlines()
        )
    }
    caches = [infer / "responses", Path("results/career-relations-expanded/topic_inference/responses")]
    arms = {
        n: {}
        for n in (
            "before_rule",
            "before_slm",
            "before_hybrid",
            "production_rule",
            "production_rule_revision_context",
            "separate_slm",
            "validated_hybrid",
            "production_rule_reference_endpoints",
            "slm_reference_endpoints",
            "hybrid_reference_endpoints",
        )
    }
    coverage = Counter()
    support = Counter()
    for sample, reference in gold.items():
        w = windows[sample]
        answer = read_json(out / "checkpoints" / (sample + ".json"))
        for stage in ("ner", "re", "reference_endpoints_re"):
            coverage[stage + ":" + answer[stage]["status"]] += 1
        entities = json.loads(reference["entities_json"])
        support.update(("entity", e["type"]) for e in entities)
        support.update(("relation", e["type"]) for e in json.loads(reference["relations_json"]))
        coverage["gold_unresolved_links"] += sum(
            e["target"] == "UNRESOLVED" for e in json.loads(reference["links_json"])
        )
        old_rule, old_slm, new_slm, oracle_rule, oracle_slm = [
            Predictions(w["text"], dictionary) for _ in range(5)
        ]
        apply_rules(old_rule, dictionary)
        old_hybrid = cloned(old_rule)
        filename = sample + ".json"
        path = infer / "retries" / filename
        state = read_json(path if path.is_file() else infer / "windows" / filename)
        payload = (
            cached_response(w, names, identity, caches, state) if state["status"] == "returned" else None
        )
        coverage["historical_cached_output" if payload is not None else "historical_no_output"] += 1
        if payload is not None:
            apply_slm(old_slm, payload, schema)
        apply_validated(old_hybrid, w, state, dictionary, schema)
        production_rule = cloned(old_rule)
        apply_existing_text_validators(production_rule, w, schema)
        apply_rule_receipts(production_rule, w, receipts)
        revisional = cloned(production_rule)
        apply_rule_receipts(revisional, w, receipts, revision_context=True)
        detected = answer["detected_entities"]
        apply_new_re(new_slm, detected, answer["re"], schema, w)
        hybrid = cloned(production_rule)
        apply_new_re(hybrid, detected, answer["re"], schema, w, validate=True)
        endpoint_set(oracle_rule, entities)
        oracle_rule.relations = {
            (kind, by_ref_a, by_ref_b, scope, event)
            for kind, a, b, scope, event in production_rule.relations
            for by_ref_a in [
                oracle_rule.entities.get(
                    next(k for k, v in production_rule.entities.items() if v["id"] == a), {}
                ).get("id")
            ]
            for by_ref_b in [
                oracle_rule.entities.get(
                    next(k for k, v in production_rule.entities.items() if v["id"] == b), {}
                ).get("id")
            ]
            if by_ref_a and by_ref_b
        }
        apply_existing_text_validators(oracle_rule, w, schema)
        apply_rule_receipts(oracle_rule, w, receipts)
        apply_new_re(oracle_slm, entities, answer["reference_endpoints_re"], schema, w)
        oracle_hybrid = cloned(oracle_rule)
        apply_new_re(oracle_hybrid, entities, answer["reference_endpoints_re"], schema, w, validate=True)
        for name, prediction in zip(
            arms,
            (
                old_rule,
                old_slm,
                old_hybrid,
                production_rule,
                revisional,
                new_slm,
                hybrid,
                oracle_rule,
                oracle_slm,
                oracle_hybrid,
            ),
            strict=True,
        ):
            arms[name][sample] = prediction.row()

    report = Path("reports/research_execution/career_relations/heldout_audit")
    report.mkdir(parents=True, exist_ok=True)
    metrics = {}
    for method, predictions in arms.items():
        a = evaluate(unscoped(gold), unscoped(predictions), schema)["tasks"]
        b = entity_relation_metrics(gold, predictions, schema)["tasks"]
        if method.endswith("_reference_endpoints"):
            a = {"RE": a["RE"]}
        metrics[method] = {"mention": a, "linked_entity": b}
    write_json(
        report / "catalogue_audit.json",
        {
            "prediction_dictionary": catalogue_audit(dictionary),
            "frozen_reference_catalogue": catalogue_audit(final),
            "production_predicate_attribution": {
                f"{kind}:{method}": n
                for (kind, method), n in Counter(
                    (edge["relation"], edge["attribution_method"])
                    for edge in graph["edges"]
                    if edge["relation"] in TOPIC
                ).items()
            },
            "coverage": dict(coverage),
            "support": {f"{kind}:{label}": n for (kind, label), n in support.items()},
        },
    )
    write_json(report / "metrics.json", metrics)
    write_json(report / "run_manifest.json", read_json(out / "run_manifest.json"))
    write_json(report / "reference_manifest.json", ref)
    with (report / "before_after.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["pipeline", "matching", "task", "averaging", "precision", "recall", "f1"])
        for method, variants in metrics.items():
            for variant, tasks in variants.items():
                for task, result in tasks.items():
                    for average in ("micro", "macro"):
                        writer.writerow(
                            [
                                method,
                                variant,
                                task,
                                average,
                                *[result[average][k] for k in ("precision", "recall", "f1")],
                            ]
                        )
    for method, variants in metrics.items():
        print(
            method,
            {
                f"{v}/{t}": round(r["micro"]["f1"], 4)
                for v, tasks in variants.items()
                for t, r in tasks.items()
            },
        )
    print("coverage", dict(coverage))


if __name__ == "__main__":
    main()
