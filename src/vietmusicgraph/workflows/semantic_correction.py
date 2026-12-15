"""Build an evidence-gated semantic candidate from the frozen G2 export."""

import csv
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.knowledge_graph.evidence import add_evidence, edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.snapshot import export_run, verify_run

RUN_ID = "G3-semantic-corrected"
PARENT_ID = "career-relations-full-inference-g2"
ROLES = {"PERFORMED", "PRODUCED"}
STORAGE = {"permitted", "CC-BY-SA_attribution_required"}


def write_rows(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def correct_edges(preview, credits):
    """Keep corroboration explicit and preserve default-role evidence for replay."""
    semantic, discovery, decisions = [], [], []
    used = set()
    for original in preview["edges"]:
        parent_id = relationship_id(original)
        relation = original["relation"]
        edge = {**original, "run_id": RUN_ID, "g2_edge_id": parent_id}
        default_role = relation in ROLES and original["attribution_method"] == "artist_default_role"
        catalog = relation == "CATALOG_ASSOCIATION"
        reason = "retained_parent_candidate"
        if default_role and parent_id in credits:
            credit = credits[parent_id]
            if (
                credit["relation"] != relation
                or not all(
                    str(credit[field]).strip()
                    for field in ("source_record", "evidence", "attribution_method")
                )
                or urlsplit(credit["source_url"]).scheme != "https"
            ):
                raise ValueError(f"Invalid recording-specific credit for {parent_id}")
            direct = {
                **credit,
                "validation_status": "source_supported_candidate",
                "storage_rights": "pending",
            }
            edge["evidence_records"] = edge_evidence(original)
            edge.update({k: v for k, v in direct.items() if k != "relation"})
            add_evidence(edge, direct)
            used.add(parent_id)
            reason = "recording_specific_credit"
        elif default_role or catalog:
            reason = "default_role_is_catalog_only" if default_role else "existing_catalog_discovery"
            discovery.append(
                {
                    "run_id": RUN_ID,
                    "source": original["source"],
                    "target": original["target"],
                    "relation": "CATALOG_ASSOCIATION",
                    "validation_status": "catalog_discovery",
                    "reason": reason,
                    "parent_relationship": original,
                }
            )
        if reason in {"retained_parent_candidate", "recording_specific_credit"}:
            semantic.append(edge)
        decisions.append(
            {
                "g2_edge_id": parent_id,
                "g2_relation": relation,
                "g3_relation": "CATALOG_ASSOCIATION" if reason.endswith(("only", "discovery")) else relation,
                "reason": reason,
                "source_host": urlsplit(original["source_url"]).hostname or "missing",
            }
        )
    if used != credits.keys():
        raise ValueError("A credit does not match a default-role edge of the bound parent")
    return semantic, discovery, decisions


def build_semantic_correction(parent: Path, output: Path, credit_file: Path, *, revision: str):
    manifest = verify_run(parent)
    if manifest["id"] != PARENT_ID:
        raise ValueError("Expected the official G2 parent")
    registry = read_json(credit_file)
    if registry["parent_preview_sha256"] != manifest["checksums"]["preview.json"]:
        raise ValueError("Credit registry does not match frozen parent")
    if output.exists():
        raise FileExistsError(str(output))
    preview = read_json(parent / "preview.json")
    semantic, discovery, decisions = correct_edges(preview, registry["credits"])
    nodes = [{**row, "run_id": RUN_ID} for row in preview["nodes"]]
    graph = {"run_id": RUN_ID, "baseline_run_id": PARENT_ID, "nodes": nodes, "edges": semantic}
    counts = Counter(edge["relation"] for edge in semantic)
    earlier = Counter(edge["relation"] for edge in preview["edges"])
    comparison = [
        {"relation": rel, "g2_edges": earlier[rel], "g3_semantic_edges": counts[rel]}
        for rel in sorted(earlier.keys() | counts.keys())
    ]
    rights = Counter()
    for layer, edges in (
        ("semantic", semantic),
        ("discovery", (row["parent_relationship"] for row in discovery)),
    ):
        for row in edges:
            statuses = sorted({e["storage_rights"] for e in edge_evidence(row)})
            rights[layer, "|".join(statuses), set(statuses) <= STORAGE] += 1
    rights_rows = [
        {"layer": k[0], "evidence_statuses": k[1], "evidence_precheck": k[2], "count": n}
        for k, n in sorted(rights.items())
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".g3-stage-") as staging:
        dest = Path(staging) / "snapshot"
        dest.mkdir()
        atomic_json(dest / "parent_manifest.json", manifest)
        atomic_json(dest / "discovery.json", discovery)
        for filename, rows in (
            ("edge_decisions.csv", decisions),
            ("before_after.csv", comparison),
            ("source_rights.csv", rights_rows),
        ):
            write_rows(dest / filename, rows, list(rows[0]))
        result = export_run(
            dest,
            graph,
            configuration={
                "credit_registry_sha256": sha256(credit_file),
                "parent_preview_sha256": manifest["checksums"]["preview.json"],
                "discovery_edges": len(discovery),
                "review": "AI-assisted verification",
            },
            sources=[PARENT_ID],
            code_commit=revision,
            rights="Inherits source-specific rights; evidence precheck does not authorize durable storage.",
            extra_files=(
                "parent_manifest.json",
                "discovery.json",
                "edge_decisions.csv",
                "before_after.csv",
                "source_rights.csv",
            ),
            lifecycle="G3",
        )
        verify_run(dest)
        dest.rename(output)
    return result
