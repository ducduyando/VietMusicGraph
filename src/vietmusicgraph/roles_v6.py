"""Role priors and conservative recording-credit audit for v6."""
from collections import Counter
import csv
from pathlib import Path

from .models import SCHEMA
from .normalize import accentless_candidate_key, match_key

ALLOWED_ROLES = {"rapper", "singer", "producer", "DJ", "songwriter", "composer", "hybrid", "unknown"}
ROLE_RELATIONS = {"PERFORMED", "PRODUCED", "SONGWRITER_OF"}


def load_role_priors(path):
    priors = {}
    with Path(path).open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            primary = row["primary_role"].strip()
            secondary = [r.strip() for r in row["secondary_roles"].split("|") if r.strip()]
            if primary not in ALLOWED_ROLES or any(r not in ALLOWED_ROLES for r in secondary):
                raise ValueError("Unsupported artist role prior")
            key = match_key(row["name"])
            if key in priors:
                raise ValueError("Duplicate role prior")
            priors[key] = {"primary_role": primary, "secondary_roles": secondary,
                           "role_prior_source": row["source_system"],
                           "role_prior_status": row["validation_status"],
                           "role_source": row["source_system"], "role_confidence": 0.2}
    return priors


def apply_role_priors(nodes, priors):
    for node in nodes:
        if node["type"] != "Artist":
            continue
        prior = priors.get(match_key(node["name"]))
        node.update(prior or {"primary_role": "unknown", "secondary_roles": [],
                              "role_prior_source": "unavailable", "role_prior_status": "unresolved",
                              "role_source": "unavailable", "role_confidence": 0.0})
    return nodes


def roles_from_occupation_text(text):
    """Classify a stated occupation without assigning any song credit."""
    key = accentless_candidate_key(text or "")
    terms = [("rapper", ("rapper", "rap")), ("singer", ("ca si", "singer")),
             ("producer", ("nha san xuat am nhac", "music producer", "producer")),
             ("DJ", ("dj",)), ("composer", ("nhac si", "composer", "songwriter"))]
    found = []
    for role, words in terms:
        if any(w in key for w in words):
            found.append(role)
    return (found[0], found[1:]) if found else ("unknown", [])


def audit_catalog_credits(nodes, edges):
    """Remove source catalog associations from role-specific graph edges.

    Existing preview edges are unchanged on disk. The returned associations
    preserve the source record outside the v6 relationship set.
    """
    node_types = {n["id"]: n["type"] for n in nodes}
    accepted, associations = [], []
    stats = Counter()
    for edge in edges:
        relation = edge["relation"]
        if relation in ROLE_RELATIONS and edge.get("source_system") == "itunes":
            associations.append({
                "artist_id": edge["source"], "song_id": edge["target"],
                "source_system": "itunes", "source_url": edge.get("source_url", ""),
                "source_record": edge.get("source_record", ""),
                "evidence": edge.get("evidence", ""),
                "previous_relation": relation,
                "previous_validation_status": edge.get("validation_status", ""),
                "role_status": "unresolved", "reason": "catalog_artist_id_is_not_role_credit",
            })
            stats[relation + "_downgraded"] += 1
            continue
        if relation in ROLE_RELATIONS:
            if edge.get("validation_status") != "role_verified" or not edge.get("evidence") or not edge.get("source_url"):
                associations.append({
                    "artist_id": edge["source"], "song_id": edge["target"],
                    "source_system": edge.get("source_system", ""),
                    "source_url": edge.get("source_url", ""),
                    "source_record": edge.get("source_record", ""),
                    "evidence": edge.get("evidence", ""),
                    "previous_relation": relation,
                    "previous_validation_status": edge.get("validation_status", ""),
                    "role_status": "unresolved", "reason": "role_evidence_not_verified",
                })
                stats[relation + "_downgraded"] += 1
                continue
            stats[relation + "_kept"] += 1
        if relation not in SCHEMA or edge["source"] not in node_types or edge["target"] not in node_types:
            raise ValueError("Invalid v5 edge while building v6")
        accepted.append(dict(edge))
    for relation in ROLE_RELATIONS:
        stats[relation + "_kept"] += 0
        stats[relation + "_downgraded"] += 0
    return accepted, associations, dict(stats)


def add_role_credit(edges, nodes, *, artist_id, song_id, relation, role_evidence, source_url,
                    source_system, source_record, recording_id=None):
    """Require explicit role and recording identity; work-only credit is insufficient."""
    if relation not in ROLE_RELATIONS:
        raise ValueError("Unsupported role relation")
    byid = {n["id"]: n for n in nodes}
    if artist_id not in byid or song_id not in byid or (byid[artist_id]["type"], byid[song_id]["type"]) != SCHEMA[relation]:
        raise ValueError("Missing or mistyped role endpoint")
    if not all((role_evidence, source_url, source_system, source_record, recording_id)):
        raise ValueError("Role credit needs explicit evidence and recording ID")
    if recording_id != song_id:
        raise ValueError("Work credit cannot be applied to a different recording")
    if relation == "PRODUCED" and "produc" not in role_evidence.casefold() and "sản xuất" not in role_evidence.casefold():
        raise ValueError("Producer role not explicit")
    if relation == "PERFORMED" and not any(word in role_evidence.casefold() for word in ("perform", "biểu diễn", "trình bày", "vocal", "rap")):
        raise ValueError("Performer role not explicit")
    if relation == "SONGWRITER_OF" and not any(word in role_evidence.casefold() for word in ("compos", "lyric", "sáng tác", "viết lời", "nhạc sĩ")):
        raise ValueError("Songwriter role not explicit")
    key = (artist_id, relation, song_id)
    if any((e["source"], e["relation"], e["target"]) == key for e in edges):
        return False
    edges.append({"source": artist_id, "target": song_id, "relation": relation,
                  "source_url": source_url, "source_system": source_system,
                  "source_record": source_record, "evidence": role_evidence,
                  "validation_status": "role_verified", "storage_rights": "pending",
                  "recording_id": recording_id})
    return True
