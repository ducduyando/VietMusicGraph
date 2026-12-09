"""Measure improved graph answerability on questions selected from added credits."""

from collections import Counter

from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import identifier
from vietmusicgraph.graphrag.service import GraphQA

QUESTIONS = {
    "PERFORMED": 'Ai trình bày "{name}"?',
    "FEATURED_ON": 'Ai trình bày "{name}"?',
    "PRODUCED": 'Ai sản xuất "{name}"?',
    "SONGWRITER_OF": 'Ai sáng tác "{name}"?',
    "CONTAINS": 'Danh sách ca khúc của album "{name}" gồm những bài nào?',
}


def enrichment_questions(snapshots, output, *, limit=40):
    services = {name: GraphQA.from_paths(path, eligibility="working") for name, path in snapshots.items()}
    before, improved = services["g0"], services["improved_g2"]
    signatures = {(e["source"], e["relation"], e["target"]) for e in before.repository.edges.values()}
    candidates = [
        e
        for e in improved.repository.edges.values()
        if e["relation"] in QUESTIONS and (e["source"], e["relation"], e["target"]) not in signatures
    ]
    questions, comparisons, seen = [], [], set()
    by_relation = Counter()
    for edge in sorted(candidates, key=lambda item: (item["relation"], item["id"])):
        predicate = edge["relation"]
        target = edge["source"] if predicate == "CONTAINS" else edge["target"]
        name = improved.repository.nodes[target]["name"]
        query = QUESTIONS[predicate].format(name=name)
        if query in seen or by_relation[predicate] >= 14:
            continue
        seen.add(query)
        answers = {
            version: service.answer(query, method="deterministic") for version, service in services.items()
        }
        reference = answers["improved_g2"]
        if reference["abstained"] or edge["id"] not in {fact["id"] for fact in reference["facts"]}:
            continue
        if set(reference["answer_entities"]) == set(answers["g0"]["answer_entities"]):
            continue
        key = identifier(query, predicate, target)
        by_relation[predicate] += 1
        questions.append(
            {
                "question_id": key,
                "question": query,
                "added_relationship": edge["id"],
                "relation": predicate,
                "answers": reference["answer_entities"],
                "paths": reference["paths"],
                "evidence": reference["sources"],
                "answerable_by_snapshot": {
                    label: not response["abstained"] for label, response in answers.items()
                },
            }
        )
        for label, response in answers.items():
            comparisons.append(
                {
                    "question_id": key,
                    "snapshot": label,
                    "answerable": not response["abstained"],
                    "matches_improved_reference": set(response["answer_entities"])
                    == set(reference["answer_entities"]),
                    "g0_answerable": not answers["g0"]["abstained"],
                    "new_answer_count": len(
                        set(response["answer_entities"]) - set(answers["g0"]["answer_entities"])
                    ),
                }
            )
        if len(questions) >= limit:
            break
    aggregate = []
    for label in services:
        rows = [row for row in comparisons if row["snapshot"] == label]
        common = [row for row in rows if row["g0_answerable"] and row["answerable"]]
        aggregate.append(
            {
                "snapshot": label,
                "questions": len(rows),
                "answerable": sum(row["answerable"] for row in rows),
                "newly_answerable_vs_g0": sum(row["answerable"] and not row["g0_answerable"] for row in rows),
                "common_answerable": len(common),
                "common_match_improved_reference": sum(row["matches_improved_reference"] for row in common),
            }
        )
    jsonl(output / "benchmark_questions.jsonl", questions)
    write_table(output / "item_answerability.csv", comparisons)
    write_table(output / "enrichment_answerability.csv", aggregate)
    stats = {
        "status": "PASS" if len(questions) >= 30 else "PARTIAL",
        "question_count": len(questions),
        "relation_distribution": dict(by_relation),
        "scope": "answerability against graph-derived references",
        "snapshot_sha256": {name: sha256(path / "manifest.json") for name, path in snapshots.items()},
    }
    atomic_json(output / "benchmark_manifest.json", stats)
    return stats
