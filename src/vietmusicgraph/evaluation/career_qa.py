"""Evaluate topic queries against graph-derived, evidence-linked references."""

from collections import defaultdict
import networkx as nx

from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.graphrag.career_reasoning import SPECS
from vietmusicgraph.graphrag.service import GraphQA

QUESTIONS = {
    "exclusive_songwriters": 'Những nhạc sĩ nào viết riêng cho "{}"?',
    "exclusive_songwriting_targets": '"{}" viết riêng cho những ca sĩ nào?',
    "performance_partners": '"{}" từng biểu diễn cùng ai?',
    "duet_partners": '"{}" từng song ca với ai?',
    "group_cofounders": '"{}" từng cùng thành lập nhóm với ai?',
    "group_membership": '"{}" từng thuộc nhóm nhạc nào?',
    "artist_management_history": '"{}" từng thuộc công ty quản lý nào?',
    "former_management": 'Công ty quản lý cũ của "{}" là đơn vị nào?',
    "terminated_management": '"{}" đã chấm dứt hợp đồng với công ty nào?',
    "expired_management": '"{}" có hợp đồng hết hạn với công ty nào?',
    "current_management": 'Công ty nào đang quản lý "{}"?',
    "record_labels": 'Hãng đĩa nào từng gắn với "{}"?',
    "mentors": '"{}" từng là học trò của ai?',
    "students": 'Ai là học trò của "{}"?',
}


def evaluate_career_qa(snapshot, output):
    service = GraphQA.from_paths(snapshot, eligibility="working")
    graph = service.repository
    records = []
    rows = list(graph.edges.values())
    for intent, phrase in QUESTIONS.items():
        predicates, direction, _ = SPECS[intent]
        references = defaultdict(set)
        for edge in rows:
            if edge["relation"] not in predicates:
                continue
            if intent == "duet_partners" and edge.get("performance_kind") != "duet":
                continue
            if intent == "current_management" and edge.get("contract_status") != "active":
                continue
            if intent == "terminated_management" and edge.get("event_type") != "termination":
                continue
            if intent == "expired_management" and edge.get("event_type") != "expiration":
                continue
            if intent == "former_management" and edge.get("contract_status") not in {
                "terminated",
                "historical",
            }:
                continue
            pairs = (
                [(edge["target"], edge["source"])]
                if direction == "in"
                else [(edge["source"], edge["target"])]
            )
            for one, two in pairs:
                references[one].add(two)
        if not references and intent in {
            "current_management",
            "former_management",
            "terminated_management",
            "expired_management",
        }:
            for row in rows:
                if row["relation"] == "MANAGED_BY":
                    references[row["source"]] = set()
                    break
        for subject, expected in sorted(references.items())[:8]:
            records.append((intent, phrase.format(graph.nodes[subject]["name"]), (subject,), expected))
    for intent, relation, phrase, match_scope in (
        ("shared_management", "MANAGED_BY", '"{}" và "{}" từng cùng công ty quản lý nào?', False),
        ("shared_record_label", "SIGNED_TO_LABEL", '"{}" và "{}" có chung hãng đĩa nào?', False),
        ("shared_coach", "COACHED_BY", '"{}" và "{}" có cùng huấn luyện viên nào?', True),
    ):
        by_target = defaultdict(set)
        for edge in rows:
            if edge["relation"] == relation:
                scope = edge.get("competition_id") or edge.get("stage_scope") if match_scope else None
                if not match_scope or scope:
                    by_target[edge["target"], scope].add(edge["source"])
        emitted = set()
        for group in sorted(by_target.values(), key=lambda ids: sorted(ids)):
            if len(group) < 2:
                continue
            subjects = tuple(sorted(group)[:2])
            if subjects in emitted:
                continue
            emitted.add(subjects)
            expected = {target for (target, _), ids in by_target.items() if set(subjects) <= ids}
            records.append(
                (intent, phrase.format(*(graph.nodes[n]["name"] for n in subjects)), subjects, expected)
            )
            if len(emitted) >= 6:
                break
    traversal = nx.Graph()
    for edge in rows:
        if edge["relation"] in SPECS["cross_relation_path"][0]:
            traversal.add_edge(edge["source"], edge["target"], predicate=edge["relation"])
    lengths = defaultdict(int)
    for start in sorted(traversal):
        if graph.nodes[start]["type"] != "Artist":
            continue
        for end, path in nx.single_source_shortest_path(traversal, start, cutoff=4).items():
            hops = len(path) - 1
            if (
                not 3 <= hops <= 4
                or lengths[hops] >= 4
                or start >= end
                or graph.nodes[end]["type"] != "Artist"
            ):
                continue
            if len({traversal[a][b]["predicate"] for a, b in zip(path, path[1:])}) < 2:
                continue
            first, second = graph.nodes[start]["name"], graph.nodes[end]["name"]
            records.append(
                (
                    "cross_relation_path",
                    f'Tìm đường đi đa quan hệ giữa "{first}" và "{second}".',
                    (start, end),
                    {end},
                )
            )
            lengths[hops] += 1
    scored = []
    for intent, question, subjects, expected in records:
        answer = service.answer(question, method="deterministic", limit=25)
        found = set(answer["answer_entities"])
        scored.append(
            {
                "question": question,
                "intent": intent,
                "reference_subjects": subjects,
                "reference_answer": sorted(expected),
                "expected_abstention": not expected,
                "intent_match": answer["intent"] == intent,
                "entity_match": set(answer["plan"]["selected_entities"]) == set(subjects),
                "exact_match": found == expected and answer["abstained"] == (not expected),
                "f1": 2 * len(expected & found) / (len(expected) + len(found))
                if expected or found
                else float(answer["abstained"]),
                "abstention_correct": answer["abstained"] == (not expected),
                "path_valid": all(path["relationship_ids"] for path in answer["paths"]) if found else None,
                "citation_valid": bool(answer["sources"]) if found else None,
                "latency_ms": answer["latency_ms"],
            }
        )
    fields = (
        "intent_match",
        "entity_match",
        "exact_match",
        "f1",
        "abstention_correct",
        "path_valid",
        "citation_valid",
        "latency_ms",
    )
    aggregates = []
    for intent in sorted({r["intent"] for r in scored}):
        items = [r for r in scored if r["intent"] == intent]
        table = {"intent": intent, "n": len(items)}
        for field in fields:
            values = [r[field] for r in items if r[field] is not None]
            table[field] = sum(values) / len(values) if values else None
            table[field + "_n"] = len(values)
        aggregates.append(table)
    jsonl(output / "item_scores.jsonl", scored)
    write_table(output / "topic_qa_metrics.csv", aggregates)
    summary = {
        "snapshot": graph.snapshot_id,
        "reference_scope": "graph_derived",
        "questions": len(scored),
        "exact_matches": sum(r["exact_match"] for r in scored),
        "intent_matches": sum(r["intent_match"] for r in scored),
        "entity_matches": sum(r["entity_match"] for r in scored),
        "macro_f1": sum(r["f1"] for r in scored) / len(scored) if scored else None,
        "cross_relation_reference_hops": dict(lengths),
    }
    atomic_json(output / "summary.json", summary)
    return summary
