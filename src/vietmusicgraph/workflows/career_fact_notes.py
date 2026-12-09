"""Merge source-checked factual summaries, never newspaper article text."""

from collections import Counter
from hashlib import sha256
from urllib.parse import urlsplit

import yaml

from vietmusicgraph.enrichment.music_extraction import identifier
from vietmusicgraph.ingestion.adapters.career_citations import canonical_url
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.preprocessing.normalize import match_key

TYPES = {
    "WROTE_EXCLUSIVELY_FOR": "Artist",
    "PERFORMED_WITH": "Artist",
    "MANAGED_BY": "Organization",
    "SIGNED_TO_LABEL": "Organization",
    "COACHED_BY": "Artist",
    "CONTESTANT_IN": "Competition",
}


def integrate_notes(builder, file, documents):
    facts = yaml.safe_load(file.read_text(encoding="utf-8"))
    access = yaml.safe_load(file.with_name("career_source_access.yaml").read_text(encoding="utf-8"))[
        "publishers"
    ]
    counts = Counter()

    def find(kind, name):
        return [
            row["id"]
            for row in builder.nodes.values()
            if row["type"] == kind and match_key(row["name"]) == match_key(name)
        ]

    for fact in facts:
        url = canonical_url(fact["source_url"])
        host = urlsplit(url or "").hostname
        policy = access.get(host, {})
        wikipedia = fact["origin"] == "wikipedia"
        if wikipedia:
            document = documents.get(fact["document_id"])
            start, end = fact["offsets"]
            if (
                not document
                or url != canonical_url(document["revision_url"])
                or not 0 <= start < end <= len(document["text"])
                or sha256(document["text"][start:end].encode()).hexdigest() != fact["evidence_sha256"]
            ):
                counts["invalid_wikipedia_span"] += 1
                continue
        elif policy.get("access") != "metadata_and_fact_notes" or policy.get("kind") != fact["origin"]:
            counts["blocked_source"] += 1
            continue
        predicate = fact["predicate"]
        kind = TYPES[predicate]
        source, target = find("Artist", fact["subject"]), find(kind, fact["object"])
        if wikipedia and (len(source) != 1 or source[0] not in document["related_entity_ids"]):
            counts["unresolved_wikipedia_subject"] += 1
            continue
        if (
            len(source) > 1
            or len(target) > 1
            or (
                predicate in {"COACHED_BY", "CONTESTANT_IN"}
                and (not source or not target or fact.get("competition") not in builder.nodes)
            )
        ):
            counts["unresolved_identity"] += 1
            continue
        if not source and not target:
            counts["unresolved_identity"] += 1
            continue
        if not source:
            a = "artist-note:" + identifier(host, fact["subject"])
            builder.node(
                "Artist", a, fact["subject"], source_urls=[url], identity_basis="source_reported_music_role"
            )
            source = [a]
        if not target:
            b = "organization-note:" + identifier(host, fact["object"])
            extra = (
                {
                    "organization_roles": [
                        "record_label" if predicate == "SIGNED_TO_LABEL" else "artist_management"
                    ]
                }
                if kind == "Organization"
                else {}
            )
            builder.node(
                kind, b, fact["object"], source_urls=[url], identity_basis="source_reported_identity", **extra
            )
            target = [b]
        a, b = source[0], target[0]
        if a == b:
            counts["invalid_endpoint"] += 1
            continue
        related = [
            e
            for e in builder.edges.values()
            if e["source"] == a and e["target"] == b and e["relation"] == predicate
        ]
        competition = fact.get("competition")
        scope = fact.get("scope")
        properties = {}
        if competition:
            scoped = [
                e
                for e in related
                if e.get("competition_id") == competition or e.get("stage_scope") == competition
            ]
            if len(scoped) > 1:
                counts["unresolved_scope"] += 1
                continue
            properties = (
                {
                    k: scoped[0][k]
                    for k in ("stage_scope", "competition_id", "relationship_scope")
                    if k in scoped[0]
                }
                if scoped
                else {"competition_id": competition}
            )
        elif scope:
            properties["relationship_scope"] = identifier(a, predicate, b, scope)
        if fact.get("event_type"):
            properties.update(
                event_type=fact["event_type"],
                contract_status="historical" if fact.get("end_date") else "unknown",
            )
        if fact.get("end_date"):
            properties.update(end_date=fact["end_date"], date_precision="day")
        before = len(builder.edges)
        edge = builder.edge(
            a,
            predicate,
            b,
            source_url=url,
            source_record=f"{fact['document_id']}:{start}:{end}"
            if wikipedia
            else f"factual-note:{identifier(url, a, predicate, b)}",
            evidence=fact["note"],
            attribution_method=f"{fact['origin']}_source_checked_factual_note",
            validation_status="source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required" if wikipedia else "pending",
            evidence_origin="career_text" if wikipedia else fact["origin"],
            evidence_format="original_factual_summary",
            publication_date=fact.get("publication_date"),
            **properties,
        )
        counts[f"{fact['origin']}_notes"] += 1
        counts[
            f"{fact['origin']}_" + ("new_edges" if len(builder.edges) > before else "additional_evidence")
        ] += 1
        if len({urlsplit(e["source_url"]).hostname for e in edge_evidence(edge)}) > 1:
            counts["cross_publisher_observations"] += 1
    return dict(counts)
