from dataclasses import asdict
from urllib.parse import urlparse
from .models import Edge, NODE_TYPES, SCHEMA


def validate_graph(graph):
    errors = []
    for node_id, node in graph.nodes.items():
        if node_id != node.id or not node.id or not node.name:
            errors.append(f"Invalid node identity: {node_id}")
        if node.node_type not in NODE_TYPES:
            errors.append(f"Unsupported node type: {node.node_type}")
        if not node.source_id or not node.source_system or not node.source_url:
            errors.append(f"Missing node provenance: {node_id}")
        if node.is_fixture != node.id.startswith("fixture:"):
            errors.append(f"Fixture namespace mismatch: {node_id}")
    facts = set()
    for edge in graph.edges.values():
        expected = Edge(**{k: v for k, v in asdict(edge).items() if k != "id"}).id
        if edge.id != expected:
            errors.append(f"Invalid edge ID: {edge.id}")
        if edge.relation not in SCHEMA:
            errors.append(f"Unsupported relation: {edge.relation}")
            continue
        source, target = graph.nodes.get(edge.source), graph.nodes.get(edge.target)
        if source is None or target is None:
            errors.append(f"Dangling edge: {edge.id}")
            continue
        if (source.node_type, target.node_type) != SCHEMA[edge.relation]:
            errors.append(f"Invalid edge direction: {edge.id}")
        if not edge.source_system or not edge.source_record or not edge.evidence.strip():
            errors.append(f"Missing edge evidence: {edge.id}")
        parsed_url = urlparse(edge.source_url)
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            errors.append(f"Invalid evidence URL: {edge.id}")
        if edge.source_system not in {"spotify", "wikipedia", "wikidata", "apple_music", "itunes", "custom"}:
            errors.append(f"Unsupported source: {edge.id}")
        if edge.is_fixture != source.is_fixture or edge.is_fixture != target.is_fixture:
            errors.append(f"Mixed fixture/live edge: {edge.id}")
        if edge.source == edge.target:
            errors.append(f"Self relation: {edge.id}")
        # Only coaching assignments need extra context beyond their endpoints.
        if edge.relation == "COACHED_BY":
            context = graph.nodes.get(edge.context)
            if context is None or context.node_type != "Competition":
                errors.append(f"Coaching needs competition context: {edge.id}")
        elif edge.context:
            errors.append(f"Extraneous context could inflate facts: {edge.id}")
        key = (edge.source, edge.relation, edge.target, edge.context)
        if key in facts:
            errors.append(f"Duplicate fact: {edge.id}")
        facts.add(key)
    if errors:
        raise ValueError("Graph validation failed:\n" + "\n".join(errors))
    return {"valid": True, "nodes": len(graph.nodes), "edges": len(graph.edges)}


def validate_experimental_evidence(graph, policy):
    validate_graph(graph)
    allowed = {"custom", "wikipedia", "wikidata", "apple_music", "itunes"}
    for node in graph.nodes.values():
        if node.source_system not in allowed or node.is_fixture:
            raise ValueError("Experimental graph contains legacy or fixture data")
        policy.require(node.source_system, "kg_storage")
        for source in set(node.properties.get("source_ids", {})) | set(node.properties.get("source_id_sets", {})):
            policy.require(source, "kg_storage")
        if node.properties.get("storage_rights") != "permitted":
            raise ValueError("Node lacks storage permission")
    for edge in graph.edges.values():
        policy.require(edge.source_system, "kg_storage")
        if edge.source_system not in allowed or edge.is_fixture:
            raise ValueError("Experimental edge contains legacy or fixture data")
        if not 0 <= edge.confidence <= 1 or edge.validation_status not in {"rule_accepted", "human_validated"}:
            raise ValueError("Edge requires confidence and validation status")
        if edge.storage_rights != "permitted" or not edge.provenance:
            raise ValueError("Edge lacks permitted provenance")
        for citation in edge.provenance:
            if not all(citation.get(k) for k in ["source_url", "source_system", "source_record", "retrieved_at", "usage_basis"]):
                raise ValueError("Incomplete provenance record")
            policy.require(citation["source_system"], "kg_storage")
    return {"valid": True, "nodes": len(graph.nodes), "edges": len(graph.edges), "rights_checked": True}


def validate_verified_kg(graph, policy):
    result = validate_experimental_evidence(graph, policy)
    current_sources = {"custom", "itunes", "wikidata", "wikipedia"}
    for node in graph.nodes.values():
        identity_sources = set(node.properties.get("source_ids", {})) | set(node.properties.get("source_id_sets", {}))
        if node.source_system not in current_sources or not identity_sources <= current_sources:
            raise ValueError("Verified KG contains a source excluded from this pipeline")
        status = node.properties.get("verification_status")
        accepted = {"human_verified"} if node.node_type in {"Artist", "Collective", "Competition", "Event"} else {"human_verified", "source_verified"}
        if status not in accepted:
            raise ValueError("Candidate identity cannot enter the verified KG")
        if node.node_type == "Song" and not node.properties.get("recording_identity_confirmed"):
            raise ValueError("Song requires a confirmed recording identity, not a work")
    return {**result, "candidate_nodes_excluded": True}
