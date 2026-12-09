"""QA checks on paired per-question outcomes and actual graph evidence."""

from collections import defaultdict
import random
from statistics import fmean

from vietmusicgraph.evaluation.qa_questions import COMPETITION, MUSIC_ROLES, PATH_ROLES, PERFORMANCE
from vietmusicgraph.knowledge_graph.evidence import edge_evidence

DIRECTIONS = {
    "credits": PERFORMANCE,
    "shared_products": MUSIC_ROLES,
    "shared_competitions": COMPETITION,
    "shared_producers": PERFORMANCE | {"PRODUCED"},
    "path": PATH_ROLES,
    "count_songs": PERFORMANCE,
    "comparison": PERFORMANCE,
}


def set_score(reference, predicted):
    reference, predicted = set(reference), set(predicted)
    hits = len(reference & predicted)
    precision = hits / len(predicted) if predicted else float(not reference)
    recall = hits / len(reference) if reference else float(not predicted)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def _safe_path(path, graph, record, *, graph_method: bool):
    if not graph_method:
        return None, None
    edges = path["relationship_ids"]
    nodes = path["entity_ids"]
    valid = bool(edges) and len(nodes) == len(edges) + 1
    if valid:
        valid = all(
            key in graph.edges and {graph.edges[key]["source"], graph.edges[key]["target"]} == {start, end}
            for key, start, end in zip(edges, nodes, nodes[1:], strict=False)
        )
    if not valid:
        return False, False
    applicable = DIRECTIONS.get(record["intent"])
    directional = not applicable or all(graph.edges[key]["relation"] in applicable for key in edges)
    if record["intent"] in {"path", "shared_products", "shared_producers", "shared_competitions"}:
        directional = directional and {nodes[0], nodes[-1]} == set(record["target_entities"])
    if record["intent"] == "shared_producers":
        directional = (
            directional
            and len(edges) == 4
            and [graph.edges[key]["relation"] == "PRODUCED" for key in edges] == [False, True, True, False]
        )
    return True, directional


def evaluate_prediction(record, result, graph, *, graph_method, corpus_source_chunks):
    no_answer = bool(result["abstained"])
    reference_entities = record["reference_entities"]
    predicted = result.get("answer_entities", ())
    precision, recall, f1 = set_score(reference_entities, predicted)
    numeric = record["reference_number"]
    number_correct = None if numeric is None else not no_answer and numeric == result.get("numeric_answer")
    paths = result.get("paths", [])
    checks = [_safe_path(path, graph, record, graph_method=graph_method) for path in paths]
    valid = [item[0] for item in checks if item[0] is not None]
    correct = [item[1] for item in checks if item[1] is not None]
    min_hops = record["required_hops"]
    hop_satisfied = (
        any(
            len(path["relationship_ids"]) >= min_hops and state[1]
            for path, state in zip(paths, checks, strict=True)
        )
        if min_hops
        else None
    )
    if not record["answerable"]:
        exact = no_answer
        precision = recall = f1 = float(exact)
    elif no_answer:
        exact = False
        precision = recall = f1 = 0.0
    elif record["intent"] == "path":
        exact = bool(hop_satisfied)
        precision = recall = f1 = float(exact)
    elif numeric is not None:
        exact = bool(number_correct)
        precision = recall = f1 = float(exact)
    else:
        exact = set(reference_entities) == set(predicted)
        if record["intent"] == "ranking":
            exact = list(reference_entities) == list(predicted)

    retrieval = result.get("retrieval", {})
    found = retrieval.get("entities", ())
    entity_targets = set(record["target_entities"])
    retrieved_chunks = retrieval.get("chunks", ())
    text_truth = set().union(*(corpus_source_chunks.get(url, ()) for url in record["reference_source_urls"]))
    graph_truth = set(record["reference_edge_ids"])
    graph_edges = {item["id"] for item in result.get("facts", ())}
    first_chunk = next((n for n, key in enumerate(retrieved_chunks, start=1) if key in text_truth), None)
    cited = [source for source in result.get("sources", ()) if source["type"] != "context_only"]
    graph_refs = {
        (row["id"], row["source_url"])
        for key in graph_edges
        if key in graph.edges
        for row in edge_evidence(graph.edges[key])
    }
    citation_checks = [
        bool(source.get("artifact"))
        if source["type"] == "analytics"
        else source.get("citation_valid")
        if source["type"] == "text_evidence"
        else (source.get("evidence_id"), source.get("url")) in graph_refs
        for source in cited
    ]
    unsupported = (not no_answer and not any(citation_checks)) or (bool(correct) and not all(correct))
    return {
        "question_id": record["question_id"],
        "question_type": record["question_type"],
        "required_hops": min_hops,
        "split": record["split"],
        "graph_snapshot": graph.snapshot_id,
        "answerable": record["answerable"],
        "abstained": no_answer,
        "exact_match": float(exact),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "numeric_correct": number_correct,
        "abstention_correct": no_answer != record["answerable"],
        "entity_target_recall": len(entity_targets & set(found)) / len(entity_targets)
        if entity_targets
        else None,
        "evidence_recall": len(graph_truth & graph_edges) / len(graph_truth)
        if graph_truth and graph_method
        else None,
        "text_source_recall_at_k": len(text_truth & set(retrieved_chunks)) / len(text_truth)
        if text_truth
        else None,
        "text_source_hit_at_k": bool(first_chunk) if text_truth else None,
        "text_source_precision_at_k": (
            len(text_truth & set(retrieved_chunks)) / max(1, len(retrieved_chunks))
        )
        if text_truth
        else None,
        "text_source_reciprocal_rank": (1 / first_chunk if first_chunk else 0.0) if text_truth else None,
        "path_validity": fmean(valid) if valid else None,
        "path_relevance": fmean(correct) if correct else None,
        "required_hop_satisfaction": bool(hop_satisfied) if min_hops and graph_method else None,
        "citation_validity": fmean(citation_checks) if citation_checks else None,
        "unsupported_answer": bool(unsupported) if not no_answer else None,
        "latency_ms": result.get("latency_ms"),
        "generation_ms": result.get("generation_ms"),
    }


def aggregate(rows, fields):
    out = {"n": len(rows)}
    for field in fields:
        values = [row[field] for row in rows if row.get(field) is not None]
        out[field] = fmean(values) if values else None
        out[f"{field}_n"] = len(values)
    return out


def quantiles(values):
    values = sorted(value for value in values if value is not None)
    if not values:
        return {"p50_ms": None, "p95_ms": None}
    return {
        "p50_ms": values[round((len(values) - 1) * 0.5)],
        "p95_ms": values[round((len(values) - 1) * 0.95)],
    }


def paired_bootstrap(scores, left, right, field, *, seed, draws=1000):
    """Question-paired percentile bootstrap conditional on one frozen test set."""
    groups = defaultdict(dict)
    for row in scores:
        if row["split"] == "test" and row["method"] in {left, right} and row.get(field) is not None:
            groups[row["question_id"]][row["method"]] = row[field]
    differences = [row[left] - row[right] for row in groups.values() if left in row and right in row]
    result = {
        "method": left,
        "comparison": right,
        "metric": field,
        "question_pairs": len(differences),
        "draws": draws,
        "seed": seed,
        "difference": None,
        "ci95_low": None,
        "ci95_high": None,
    }
    if differences:
        rng = random.Random(seed)
        samples = sorted(fmean(rng.choices(differences, k=len(differences))) for _ in range(draws))
        result.update(
            difference=fmean(differences),
            ci95_low=samples[int(0.025 * (draws - 1))],
            ci95_high=samples[int(0.975 * (draws - 1))],
        )
    return result
