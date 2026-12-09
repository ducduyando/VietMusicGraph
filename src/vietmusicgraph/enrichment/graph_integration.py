"""Promote source-aligned extractions into separate immutable G1 and G2 snapshots."""

from collections import Counter, defaultdict
from urllib.parse import urlsplit

import yaml

from vietmusicgraph.core.io import atomic_json, atomic_text, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import Dictionary, NEGATION, candidate_entity_id, key
from vietmusicgraph.evaluation.graph_quality import audit_graph, stratified
from vietmusicgraph.ingestion.adapters.music_text import SOURCE_RIGHTS
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA, relationship_id, relationship_key
from vietmusicgraph.knowledge_graph.semantic_evidence import enclosing_clause, semantic_issue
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


def _invalid(row, docs, source_nodes, *, semantic=False):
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
    if semantic:
        for endpoint, surface in ((subject_id, row["subject"]), (target_id, row["object"])):
            node = source_nodes[endpoint]
            aliases = node.get("aliases") or ()
            if isinstance(aliases, str):
                aliases = aliases.split("|")
            if key(surface) not in {key(name) for name in (node["name"], *aliases)}:
                return "endpoint_identity_mismatch"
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
    if key(row["subject"]) not in key(quote) or key(row["object"]) not in key(quote):
        return "negation_or_incomplete_evidence"
    if semantic:
        clause = enclosing_clause(document["text"], row["start"], row["end"])
        return semantic_issue(quote, row["subject"], relation, row["object"], clause=clause)
    if NEGATION.search(quote):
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


def _novel_entities(g0, docs, mentions):
    dictionary = Dictionary(g0)
    options = defaultdict(dict)
    decisions = Counter()
    for row in mentions:
        identifier = row.get("candidate_entity_id")
        if not identifier:
            continue
        kind, surface = row["type"], row["surface"]
        document = docs.get(row["document_id"])
        if (
            kind not in NODE_TYPES
            or len(surface) < 4
            or len(surface) > 160
            or not document
            or document["source_rights"] != SOURCE_RIGHTS
            or row["source_url"] != document["revision_url"]
            or urlsplit(row["source_url"]).hostname != "vi.wikipedia.org"
            or not 0 <= row["start"] < row["end"] <= len(document["text"])
            or document["text"][row["start"] : row["end"]] != surface
            or identifier != candidate_entity_id(row["document_id"], kind, surface)
        ):
            decisions["invalid_span_or_type"] += 1
            continue
        _, matches, method = dictionary.resolve(surface, kind)
        if matches or method != "new_candidate":
            decisions["existing_or_ambiguous_identity"] += 1
            continue
        options[(kind, key(surface))].setdefault(identifier, row)
    candidates = {}
    for rows in options.values():
        if len(rows) != 1:
            decisions["cross_document_identity_unresolved"] += len(rows)
            continue
        identifier, row = next(iter(rows.items()))
        candidates[identifier] = {
            "id": identifier,
            "type": row["type"],
            "name": row["surface"],
            "source_urls": [row["source_url"]],
            "source_record": row["document_id"],
            "source_span": [row["start"], row["end"]],
            "source_rights": docs[row["document_id"]]["source_rights"],
            "validation_status": "source_supported_candidate",
        }
    return candidates, decisions


def _assemble(g0, docs, rows, run_id, new_nodes, *, candidate_stage=False, semantic=False):
    builder = _graph(run_id, g0)
    endpoint_nodes = {**builder.nodes, **new_nodes}
    scopes = defaultdict(list)
    for scope in builder.edges:
        scopes[scope[:3]].append(scope)
    accepted, rejected, operations = [], [], []
    anchored_new = set()
    for row in rows:
        endpoints = {row["subject_id"], row["object_id"]}
        novel = endpoints & new_nodes.keys()
        if (
            len(novel) == 1
            and not row.get("semantic_reason")
            and not _invalid(row, docs, endpoint_nodes, semantic=semantic)
            and all(new_nodes[i]["source_record"] == row["document_id"] for i in novel)
        ):
            anchored_new.update(novel)
    for row in rows:
        issue = _invalid(row, docs, endpoint_nodes, semantic=semantic)
        signature = (row["subject_id"], row["predicate"], row["object_id"])
        novel = [node for node in (signature[0], signature[2]) if node in new_nodes]
        if novel and (
            not anchored_new.intersection(novel)
            or any(new_nodes[i]["source_record"] != row["document_id"] for i in novel)
        ):
            issue = "unresolved_new_entity_identity_context"
        if issue or len(scopes[signature]) > 1:
            rejected.append({**row, "reason": issue or "historical_scope_ambiguous"})
            continue
        scope = scopes[signature][0] if scopes[signature] else None
        existing = builder.edges.get(scope)
        for identifier in novel:
            node = new_nodes[identifier]
            if identifier not in builder.nodes:
                builder.node(
                    node["type"],
                    identifier,
                    node["name"],
                    **{k: v for k, v in node.items() if k not in {"id", "type", "name"}},
                )
        scope_properties = {}
        if existing:
            scope_properties = {k: existing[k] for k in ("stage_scope", "competition_id") if existing.get(k)}
        elif builder.nodes[row["object_id"]]["type"] == "Competition":
            scope_properties["competition_id"] = row["object_id"]
        prior = len(edge_evidence(existing)) if existing else 0
        receipt = builder.edge(
            signature[0],
            signature[1],
            signature[2],
            source_url=row["source_url"],
            source_record=f"{row['document_id']}:{row['start']}:{row['end']}",
            evidence=row["evidence"],
            attribution_method=row["method"],
            validation_status=(
                "inferred_candidate"
                if candidate_stage and row.get("semantic_reason")
                else "source_supported_candidate"
            ),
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
    return builder, accepted, rejected, operations


def run_enrichment(
    root,
    output,
    config_path,
    prediction_path,
    run_id,
    *,
    code_commit=None,
    snapshot_dir=None,
    entities_path=None,
):
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    g0 = read_preview(root / cfg["source_snapshot"] / "preview.json")
    docs = {r["document_id"]: r for r in read_jsonl(root / "data/canonical/corpus/documents.jsonl")}
    rows = read_jsonl(prediction_path)
    new_nodes, entity_decisions = (
        _novel_entities(g0, docs, read_jsonl(entities_path)) if entities_path else ({}, Counter())
    )
    g1_builder, proposed, initial_rejections, _ = _assemble(
        g0, docs, rows, run_id + "-g1", new_nodes, candidate_stage=bool(entities_path)
    )
    g1 = _derived(g1_builder, g0, lifecycle="G1")
    g1_builder.validate()
    if entities_path:
        g2_builder, accepted, semantic_rejections, operations = _assemble(
            g0, docs, proposed, run_id + "-g2", new_nodes, semantic=True
        )
        rejected = initial_rejections + semantic_rejections
    else:
        g2_builder, accepted, rejected, operations = _assemble(g0, docs, rows, run_id + "-g2", {})
    g2_builder.validate()
    g2 = _derived(g2_builder, g1, lifecycle="G2")
    rights = "Private candidate graph. Historical iTunes restrictions and Wikimedia attribution preserved."
    fingerprint = {
        "source_graph_sha256": sha256(root / cfg["source_snapshot"] / "preview.json"),
        "prediction_sha256": sha256(prediction_path),
        "config_sha256": sha256(config_path),
        "seed": cfg["seed"],
    }
    if entities_path:
        fingerprint["entity_predictions_sha256"] = sha256(entities_path)
        fingerprint["corpus_manifest_sha256"] = sha256(root / "data/canonical/corpus/manifest.json")
        fingerprint["semantic_gate"] = "explicit_directional_binding_v2"
    candidate = snapshot_dir / "G1" if snapshot_dir is not None else root / cfg["candidate_snapshot"]
    validated = snapshot_dir / "G2" if snapshot_dir is not None else root / cfg["validated_snapshot"]
    _write_snapshot(candidate, g1, fingerprint, rights, code_commit)
    _write_snapshot(validated, g2, fingerprint, rights, code_commit)
    graphs = {"G0": g0, "G1": g1, "G2": g2}
    previous = root / cfg["validated_snapshot"] / "preview.json"
    if entities_path and previous.is_file() and previous != validated / "preview.json":
        graphs["previous_G2"] = read_preview(previous)
    metrics = {name: audit_graph(graph) for name, graph in graphs.items()}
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
            "largest_component_ratio": row["connectivity"]["largest_component"] / max(1, row["nodes"]),
        }
        for name, row in metrics.items()
    ]
    added = [row for identifier, row in new_nodes.items() if identifier in g2_builder.nodes]
    result = {
        "snapshot_ids": [g0["run_id"], g1["run_id"], g2["run_id"]],
        "operations": dict(counts),
        "new_entities": len(added),
        "rejected_candidates": len(rejected),
        "comparison": comparison,
        "g2_validation": "Independent semantic verification"
        if entities_path
        else "Automated schema and exact source-span checks",
        "candidate_rows_structurally_valid": len(proposed),
        "candidate_rows_semantically_valid": len(accepted) if entities_path else None,
        "entity_candidate_decisions": {
            **entity_decisions,
            "integrated": len(added),
            "eligible_without_supported_edge": len(new_nodes) - len(added),
        },
    }
    write_table(output / "enrichment_operations.csv", operations)
    write_table(output / "graph_comparison.csv", comparison)
    write_table(
        output / "newly_added_entities.csv",
        ({"entity_id": row["id"], "type": row["type"], "source": row["source_urls"][0]} for row in added),
        fields=("entity_id", "type", "source"),
    )
    if entities_path:
        passed = {row["candidate_id"] for row in accepted}
        jsonl(
            output / "candidate_decisions.jsonl",
            (
                {
                    "candidate_id": row["candidate_id"],
                    "decision": "accepted",
                    "reason": "explicit_source_predicate",
                }
                if row["candidate_id"] in passed
                else {
                    "candidate_id": row["candidate_id"],
                    "decision": "rejected",
                    "reason": row.get("reason", "unsupported"),
                }
                for row in (*accepted, *rejected)
            ),
        )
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
