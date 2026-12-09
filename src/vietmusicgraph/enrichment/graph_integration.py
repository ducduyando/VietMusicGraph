"""Promote source-aligned extractions into separate immutable G1 and G2 snapshots."""

from collections import Counter, defaultdict
from urllib.parse import urlsplit

import yaml

from vietmusicgraph.core.io import atomic_json, atomic_text, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import NEGATION, key
from vietmusicgraph.evaluation.graph_quality import audit_graph, stratified
from vietmusicgraph.ingestion.adapters.music_text import SOURCE_RIGHTS
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import SCHEMA, relationship_id, relationship_key
from vietmusicgraph.knowledge_graph.snapshot import export_run, read_preview, verify_run
from vietmusicgraph.workflows.research_inputs import read_jsonl


def _graph(run_id, source):
    builder = RebuildGraph(run_id)
    for node in source["nodes"]:
        builder.nodes[node["id"]] = {**node, "run_id": run_id}
    for row in source["edges"]:
        original = {**row, "run_id": run_id}
        if "evidence_records" in original:
            original["evidence_records"] = list(original["evidence_records"])
        builder.edges[relationship_key(row)] = original
    return builder


def _invalid(row, docs, source_nodes):
    document = docs.get(row["document_id"])
    subject_id, target_id = row["subject_id"], row["object_id"]
    relation = row["predicate"]
    if relation not in SCHEMA or relation == "CATALOG_ASSOCIATION" or subject_id == target_id:
        return "invalid_predicate_or_self_loop"
    if subject_id not in source_nodes or target_id not in source_nodes:
        return "unresolved_endpoint"
    sources, target = SCHEMA[relation]
    if source_nodes[subject_id]["type"] not in sources or source_nodes[target_id]["type"] != target:
        return "invalid_direction"
    if not document or document["source_rights"] != SOURCE_RIGHTS or row["source_rights"] != SOURCE_RIGHTS:
        return "rights_or_document_missing"
    if (
        row["source_url"] != document["revision_url"]
        or urlsplit(row["source_url"]).hostname != "vi.wikipedia.org"
    ):
        return "provenance_mismatch"
    quote = row["evidence"]
    if (
        not quote
        or not 0 <= row["start"] < row["end"] <= len(document["text"])
        or document["text"][row["start"] : row["end"]] != quote
    ):
        return "evidence_span_mismatch"
    if (
        NEGATION.search(quote)
        or key(row["subject"]) not in key(quote)
        or key(row["object"]) not in key(quote)
    ):
        return "negation_or_incomplete_evidence"
    return None


def _derived(builder, parent, *, lifecycle):
    return {
        "run_id": builder.run_id,
        "scope": parent["scope"],
        "baseline_run_id": parent["run_id"],
        "lifecycle": lifecycle,
        "nodes": list(builder.nodes.values()),
        "edges": list(builder.edges.values()),
    }


def _write_snapshot(destination, graph, configuration, rights, code_commit):
    if (destination / "manifest.json").exists():
        current = verify_run(destination)
        if current["id"] != graph["run_id"] or current["configuration"] != configuration:
            raise FileExistsError("A different immutable snapshot exists at " + str(destination))
        return current
    destination.mkdir(parents=True, exist_ok=True)
    jsonl(
        destination / "evidence.jsonl",
        (
            {"relationship_id": relationship_id(row), **e}
            for row in graph["edges"]
            for e in edge_evidence(row)
        ),
    )
    atomic_json(destination / "schema.json", {"accepted_relation_types": list(SCHEMA)})
    atomic_text(destination / "README.md", f"# {graph['lifecycle']}\n\n{rights}\n")
    return export_run(
        destination,
        graph,
        configuration=configuration,
        sources=[graph["baseline_run_id"]],
        code_commit=code_commit,
        rights=rights,
        extra_files=("evidence.jsonl", "schema.json", "README.md"),
        lifecycle=graph["lifecycle"],
    )


def run_enrichment(
    root, output, config_path, prediction_path, run_id, *, code_commit=None, snapshot_dir=None
):
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    g0 = read_preview(root / cfg["source_snapshot"] / "preview.json")
    docs = {r["document_id"]: r for r in read_jsonl(root / "data/canonical/corpus/documents.jsonl")}
    rows = read_jsonl(prediction_path)
    g1_builder = _graph(run_id + "-g1", g0)
    scopes = defaultdict(list)
    for scope in g1_builder.edges:
        scopes[scope[:3]].append(scope)
    accepted, rejected, operations = [], [], []
    for row in rows:
        issue = _invalid(row, docs, g1_builder.nodes)
        signature = (row["subject_id"], row["predicate"], row["object_id"])
        if issue or len(scopes[signature]) > 1:
            rejected.append({**row, "reason": issue or "historical_scope_ambiguous"})
            continue
        scope = scopes[signature][0] if scopes[signature] else None
        existing = g1_builder.edges.get(scope)
        scope_properties = {}
        if existing:
            scope_properties = {k: existing[k] for k in ("stage_scope", "competition_id") if existing.get(k)}
        elif g1_builder.nodes[row["object_id"]]["type"] == "Competition":
            scope_properties["competition_id"] = row["object_id"]
        prior = len(edge_evidence(existing)) if existing else 0
        receipt = g1_builder.edge(
            signature[0],
            signature[1],
            signature[2],
            source_url=row["source_url"],
            source_record=f"{row['document_id']}:{row['start']}:{row['end']}",
            evidence=row["evidence"],
            attribution_method=row["method"],
            validation_status="source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required",
            source_revision=docs[row["document_id"]]["source_revision"],
            **scope_properties,
        )
        if not existing:
            scopes[signature].append(relationship_key(receipt))
        action = (
            "new_relationship"
            if not existing
            else "additional_evidence"
            if len(edge_evidence(receipt)) > prior
            else "duplicate_evidence"
        )
        operations.append(
            {
                **{
                    k: row[k] for k in ("candidate_id", "subject_id", "predicate", "object_id", "document_id")
                },
                "operation": action,
                "relationship_id": relationship_id(receipt),
            }
        )
        accepted.append(row)
    g1 = _derived(g1_builder, g0, lifecycle="G1")
    g1_builder.validate()
    g2_builder = _graph(run_id + "-g2", g1)
    g2_builder.validate()
    g2 = _derived(g2_builder, g1, lifecycle="G2")
    rights = "Private candidate graph. Historical iTunes restrictions and Wikimedia attribution preserved."
    fingerprint = {
        "source_graph_sha256": sha256(root / cfg["source_snapshot"] / "preview.json"),
        "prediction_sha256": sha256(prediction_path),
        "config_sha256": sha256(config_path),
        "seed": cfg["seed"],
    }
    candidate = snapshot_dir / "G1" if snapshot_dir is not None else root / cfg["candidate_snapshot"]
    validated = snapshot_dir / "G2" if snapshot_dir is not None else root / cfg["validated_snapshot"]
    _write_snapshot(candidate, g1, fingerprint, rights, code_commit)
    _write_snapshot(validated, g2, fingerprint, rights, code_commit)
    metrics = {name: audit_graph(graph) for name, graph in (("G0", g0), ("G1", g1), ("G2", g2))}
    counts = Counter(row["operation"] for row in operations)
    comparison = [
        {
            "snapshot": name,
            "nodes": row["nodes"],
            "semantic_edges": row["semantic_relationships"],
            "discovery_edges": row["discovery_relationships"],
            "isolated": row["connectivity"]["isolated"],
            "weak_components": row["connectivity"]["components"],
            "schema": row["schema_validation"],
            "missing_evidence": row["integrity"]["missing_evidence"],
        }
        for name, row in metrics.items()
    ]
    result = {
        "snapshot_ids": [g0["run_id"], g1["run_id"], g2["run_id"]],
        "operations": dict(counts),
        "new_entities": 0,
        "rejected_candidates": len(rejected),
        "comparison": comparison,
        "g2_validation": "Automated schema and exact source-span checks, with all eligible candidate edges retained",
    }
    write_table(output / "enrichment_operations.csv", operations)
    write_table(output / "graph_comparison.csv", comparison)
    write_table(output / "newly_added_entities.csv", [], fields=("entity_id", "type", "source"))
    for action, name in (
        ("new_relationship", "newly_added_relationships"),
        ("additional_evidence", "additional_evidence"),
    ):
        write_table(
            output / f"{name}.csv",
            (row for row in operations if row["operation"] == action),
            fields=(
                "candidate_id",
                "subject_id",
                "predicate",
                "object_id",
                "document_id",
                "operation",
                "relationship_id",
            ),
        )
    rejection_fields = (
        tuple(dict.fromkeys(key for row in rejected for key in row))
        if rejected
        else ("candidate_id", "reason")
    )
    write_table(output / "rejected_candidates.csv", rejected, fields=rejection_fields)
    review = stratified(
        accepted, lambda row: (row["predicate"], row["method"]), min(60, len(accepted)), cfg["seed"]
    )
    write_table(
        output / "review_samples/enriched_edges.csv",
        ({**r, "reviewer": "", "decision": "", "notes": ""} for r in review),
    )
    atomic_json(output / "graph_quality_metrics.json", {"summary": result, "metrics": metrics})
    return result
