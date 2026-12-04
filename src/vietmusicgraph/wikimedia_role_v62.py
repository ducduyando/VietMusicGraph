"""Conservative recording-level role discovery using Wikidata statements.

P10110 must identify the exact iTunes track. The credited Artist must match an
existing Wikidata QID or P2850 iTunes artist ID. Names and occupations alone
never materialize a role edge. Wikipedia remains identity/reference context.
"""
from collections import Counter
import re

ROLE_PROPERTIES = {
    "P175": ("PERFORMED", "performer"),
    "P162": ("PRODUCED", "producer"),
    "P86": ("SONGWRITER_OF", "composer"),
    "P676": ("SONGWRITER_OF", "lyricist"),
}
FEATURE_SUFFIX = re.compile(r"\s*\((?:feat\.?|ft\.?|featuring)\s+[^)]*\)", re.IGNORECASE)


def _values(entity, prop):
    for statement in entity.get("claims", {}).get(prop, []):
        if statement.get("rank") == "deprecated":
            continue
        value = statement.get("mainsnak", {}).get("datavalue", {}).get("value")
        if value is not None:
            yield value, statement


def _item_qid(value):
    return value.get("id") if isinstance(value, dict) else None


def _track_id(value):
    value = str(value)
    return value.rsplit("?i=", 1)[-1] if "?i=" in value else value


class WikidataRoleResolver:
    def __init__(self, nodes, edges, associations, record_index, adapter):
        self.nodes = {n["id"]: n for n in nodes}
        self.edges = list(edges)
        self.associations = list(associations)
        self.records = record_index
        self.adapter = adapter
        self.stats = Counter()
        self.failures = Counter()
        self.review = []
        self.new_edges = []
        self.existing = {(e["source"], e["relation"], e["target"]) for e in edges}
        self.entity_cache = {}

    def match_recording(self, association):
        record = self.records.get(association["track_id"])
        if not record:
            return None, "missing_local_recording_metadata"
        title = FEATURE_SUFFIX.sub("", record.get("trackName", "")).strip()
        candidates = {}
        for language in ("vi", "en"):
            for item in self.adapter.search_identities(title, max_items=5, language=language):
                # Search is discovery only; P10110 is the actual match key.
                candidates[item["id"]] = item
        matched = []
        track_id = association["track_id"].rsplit(":", 1)[-1]
        entities = self.adapter.entities(candidates.keys())
        self.entity_cache.update(entities)
        for entity in entities.values():
            if any(_track_id(v) == track_id for v, _ in _values(entity, "P10110")):
                matched.append(entity)
        if len(matched) != 1:
            return None, "ambiguous_wikidata_track_id" if matched else "no_exact_wikidata_track_id"
        return matched[0], "wikidata_P10110_exact_track_id"

    def retrieve_credit_sources(self, entity):
        return entity

    def extract_role_candidates(self, entity):
        candidates = []
        for prop, (relation, role) in ROLE_PROPERTIES.items():
            for value, statement in _values(entity, prop):
                qid = _item_qid(value)
                if not qid:
                    continue
                candidates.append({"relation_type": relation, "role": role,
                                   "property_id": prop, "artist_qid": qid,
                                   "source_record": statement.get("id", ""),
                                   "reference_count": len(statement.get("references", [])),
                                   "source_url": f"https://www.wikidata.org/wiki/{entity['id']}#{prop}"})
        return candidates

    def resolve_artist_identity(self, association, candidate):
        artist = self.nodes[association["artist_id"]]
        if artist.get("wikidata_qid") == candidate["artist_qid"]:
            return "wikidata_qid_exact"
        target = self.entity_cache.get(candidate["artist_qid"])
        if not target:
            return None
        expected = association["artist_id"].rsplit(":", 1)[-1]
        if any(str(v) == expected for v, _ in _values(target, "P2850")):
            return "wikidata_P2850_exact_artist_id"
        return None

    def validate_role_evidence(self, association, candidate, recording_match_method, identity_method):
        return bool(recording_match_method == "wikidata_P10110_exact_track_id"
                    and identity_method and candidate["source_record"])

    @staticmethod
    def assign_validation_status(valid):
        return "source_supported" if valid else "unresolved"

    def materialize_role_edges(self, association, entity, candidates, recording_match_method):
        created = 0
        artist = self.nodes[association["artist_id"]]
        missing = {c["artist_qid"] for c in candidates
                   if c["artist_qid"] != artist.get("wikidata_qid")
                   and c["artist_qid"] not in self.entity_cache}
        if missing:
            self.entity_cache.update(self.adapter.entities(sorted(missing)))
        for candidate in candidates:
            identity_method = self.resolve_artist_identity(association, candidate)
            valid = self.validate_role_evidence(association, candidate,
                                                recording_match_method, identity_method)
            status = self.assign_validation_status(valid)
            if status != "source_supported":
                self.stats["credits_rejected"] += 1
                self.review.append({"artist_id": association["artist_id"],
                                    "song_id": association["track_id"], **candidate,
                                    "validation_status": status,
                                    "reason": "artist_external_id_not_verified"})
                continue
            key = association["artist_id"], candidate["relation_type"], association["track_id"]
            if key in self.existing:
                self.stats["duplicate_credit"] += 1
                continue
            edge = {"source": key[0], "target": key[2], "relation": key[1],
                    "artist_id": key[0], "song_id": key[2], "relation_type": key[1],
                    "role": candidate["role"], "source_system": "wikidata",
                    "source_url": candidate["source_url"], "source_record": candidate["source_record"],
                    "evidence": f"Wikidata {entity['id']} {candidate['property_id']} → {candidate['artist_qid']}; "
                                f"P10110 matches track {association['track_id']}",
                    "evidence_type": "structured_statement_exact_external_ids",
                    "validation_status": status, "identity_match_method": identity_method,
                    "recording_match_method": recording_match_method,
                    "reference_count": candidate["reference_count"],
                    "storage_rights": "permitted_cc0"}
            self.new_edges.append(edge)
            self.existing.add(key)
            self.stats["credits_accepted"] += 1
            created += 1
        return created

    def process(self, association):
        self.stats["associations_attempted"] += 1
        entity, match_method = self.match_recording(association)
        if entity is None:
            self.failures[match_method] += 1
            self.review.append({"artist_id": association["artist_id"],
                                "song_id": association["track_id"],
                                "reason": match_method, "validation_status": "unresolved"})
            return
        self.stats["recording_matches"] += 1
        entity = self.retrieve_credit_sources(entity)
        candidates = self.extract_role_candidates(entity)
        self.stats["credit_candidates_found"] += len(candidates)
        if not candidates:
            self.failures["wikidata_track_without_role_statements"] += 1
        self.materialize_role_edges(association, entity, candidates, match_method)


def select_pilot(associations, nodes, *, limit=40):
    by_id = {n["id"]: n for n in nodes}
    priority = ["Touliver", "2pillz", "SlimV", "Khắc Hưng", "Wxrdie", "RPT MCK",
                "tlinh", "marzuz", "Shiki"]
    buckets = {name: [] for name in priority}
    others = []
    for row in associations:
        name = by_id[row["artist_id"]]["name"]
        (buckets[name] if name in buckets else others).append(row)
    selected, seen = [], set()
    for i in range(5):
        for name in priority:
            rows = buckets[name]
            if i < len(rows) and len(selected) < limit:
                row = rows[i]
                key = row["artist_id"], row["track_id"]
                if key not in seen:
                    selected.append(row)
                    seen.add(key)
    for row in others:
        key = row["artist_id"], row["track_id"]
        if len(selected) >= limit:
            break
        if key not in seen:
            selected.append(row)
            seen.add(key)
    return selected
