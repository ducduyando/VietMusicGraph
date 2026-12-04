"""Conservative multi-source recording/role matching; no catalog credit inference."""
from collections import Counter
import re
from urllib.parse import quote

import requests

from .http import HTTPClient
from .normalize import match_key

MB_API = "https://musicbrainz.org/ws/2"
RECORDING_ROLES = {
    "producer": "PRODUCED", "vocal": "PERFORMED", "performer": "PERFORMED",
    "instrument": "PERFORMED", "featured artist": "FEATURED_ON",
}
WORK_ROLES = {"composer": "SONGWRITER_OF", "lyricist": "SONGWRITER_OF", "writer": "SONGWRITER_OF"}
FEAT = re.compile(r"\s*\((?:feat\.?|ft\.?|featuring)\s+[^)]*\)", re.IGNORECASE)


def apple_track_id(value):
    """Wikidata P10110 accepts bare trackId or albumId?i=trackId."""
    match = re.fullmatch(r"(?:[0-9]+\?i=)?([0-9]+)", str(value).strip())
    return match.group(1) if match else None


def _name(value):
    return match_key(FEAT.sub("", value or "").strip())


def _credit_names(recording):
    return {match_key(part["artist"].get("name", "")) for part in recording.get("artist-credit", [])
            if isinstance(part, dict) and isinstance(part.get("artist"), dict)}


class MusicBrainzSupplement:
    def __init__(self, contact, *, http=None):
        if not contact or not ("@" in contact or contact.startswith("https://")):
            raise ValueError("VMG_MUSICBRAINZ_CONTACT needs a real email or HTTPS URL")
        self.http = http
        if self.http is None:
            session = requests.Session()
            session.headers.update({"User-Agent": f"VietMusicGraph/6.2b ({contact})",
                                    "Accept": "application/json"})
            self.http = HTTPClient(session=session, timeout=12, retries=2, max_wait=60)

    def search(self, title, artist=None, duration_ms=None):
        safe_title = FEAT.sub("", title or "").replace('"', " ").strip()
        query = f'recording:"{safe_title}"'
        if artist:
            query += f' AND artist:"{artist.replace(chr(34), " ")}"'
        if isinstance(duration_ms, int) and duration_ms > 0:
            qdur = duration_ms // 2000
            query += f" AND qdur:[{max(0, qdur - 2)} TO {qdur + 2}]"
        return self.http.json("GET", MB_API + "/recording",
                              params={"query": query, "fmt": "json", "limit": 100})

    def recording(self, mbid):
        return self.http.json("GET", MB_API + "/recording/" + quote(mbid),
                              params={"inc": "artist-rels+work-rels", "fmt": "json"})

    def work(self, mbid):
        return self.http.json("GET", MB_API + "/work/" + quote(mbid),
                              params={"inc": "artist-rels", "fmt": "json"})

    def artist(self, mbid):
        return self.http.json("GET", MB_API + "/artist/" + quote(mbid),
                              params={"inc": "url-rels", "fmt": "json"})


class MultiSourceRoleResolver:
    def __init__(self, nodes, edges, record_index, client):
        self.nodes = {n["id"]: n for n in nodes}
        self.records = record_index
        self.client = client
        self.existing = {(e["source"], e["relation"], e["target"]) for e in edges}
        self.stats = Counter()
        self.failures = Counter()
        self.review = []
        self.new_edges = []
        self.artist_cache = {}

    def match_recording(self, association, results):
        local = self.records.get(association["track_id"])
        if not local:
            return None, "missing_local_recording_metadata", 0.0
        known_mbid = local.get("musicbrainz_recording_mbid")
        if known_mbid:
            exact = [r for r in results if r.get("id") == known_mbid]
            if len(exact) == 1:
                return exact[0], "musicbrainz_recording_mbid_exact", 1.0
        # ISRC is authoritative only when present on both sides. The current
        # iTunes checkpoint does not supply it; do not invent one.
        isrc = local.get("isrc")
        if isrc:
            exact = [r for r in results if isrc.upper() in {str(v).upper() for v in r.get("isrcs", [])}]
            if len(exact) == 1:
                return exact[0], "isrc_exact", 1.0
            if len(exact) > 1:
                return None, "ambiguous_isrc", 0.0
        matches = []
        for row in results:
            if _name(row.get("title")) != _name(local.get("trackName")):
                continue
            duration = row.get("length")
            if not isinstance(duration, int) or not local.get("trackTimeMillis") or abs(duration - local["trackTimeMillis"]) > 3000:
                continue
            mb_year, local_year = str(row.get("first-release-date", ""))[:4], str(local.get("releaseDate", ""))[:4]
            if not (mb_year.isdigit() and local_year.isdigit() and abs(int(mb_year)-int(local_year)) <= 1):
                continue
            matches.append(row)
        unique = {r.get("id"): r for r in matches if r.get("id")}
        if len(unique) != 1:
            return None, "ambiguous_context" if unique else "no_context_match", 0.0
        match = next(iter(unique.values()))
        artist_name = match_key(self.nodes[association["artist_id"]]["name"])
        if artist_name in _credit_names(match):
            return match, "title_artist_duration_year_unique", 0.85
        return match, "title_duration_year_unique_artist_unconfirmed", 0.72

    def retrieve_credit_sources(self, match):
        recording = self.client.recording(match["id"])
        works = []
        for rel in recording.get("relations", []):
            if rel.get("target-type") == "work" and rel.get("type") == "performance":
                work_id = (rel.get("work") or {}).get("id")
                if work_id:
                    works.append(self.client.work(work_id))
        return recording, works

    def extract_role_candidates(self, recording, works):
        candidates = []
        for entity, roles, kind in [(recording, RECORDING_ROLES, "recording"),
                                     *((w, WORK_ROLES, "work") for w in works)]:
            for rel in entity.get("relations", []):
                relation = roles.get((rel.get("type") or "").casefold())
                artist = rel.get("artist") if rel.get("target-type") == "artist" else None
                if relation and artist and artist.get("id"):
                    candidates.append({"relation": relation, "role": rel["type"],
                                       "artist_mbid": artist["id"], "source_kind": kind,
                                       "source_record": entity["id"],
                                       "source_url": f"https://musicbrainz.org/{kind}/{entity['id']}"})
        return candidates

    def resolve_artist_identity(self, association, candidate):
        mbid = candidate["artist_mbid"]
        if mbid not in self.artist_cache:
            self.artist_cache[mbid] = self.client.artist(mbid)
        artist = self.nodes[association["artist_id"]]
        itunes_id = association["artist_id"].rsplit(":", 1)[-1]
        qid = artist.get("wikidata_qid")
        for rel in self.artist_cache[mbid].get("relations", []):
            if rel.get("target-type") != "url":
                continue
            url = (rel.get("url") or {}).get("resource", "")
            if qid and re.search(r"wikidata\.org/(?:wiki/)?" + re.escape(qid) + r"(?:$|[?#])", url):
                return "wikidata_qid_external_link"
            if re.search(r"(?:music|itunes)\.apple\.com/.*/" + re.escape(itunes_id) + r"(?:$|[?#])", url):
                return "itunes_artist_id_external_link"
        return None

    def materialize_role_edges(self, association, recording, candidates, match_method, confidence):
        for candidate in candidates:
            identity = self.resolve_artist_identity(association, candidate)
            if not identity:
                self.stats["credits_rejected"] += 1
                self.review.append({"artist_id": association["artist_id"], "song_id": association["track_id"],
                                    **candidate, "reason": "artist_identity_no_verified_external_link",
                                    "validation_status": "unresolved"})
                continue
            key = association["artist_id"], candidate["relation"], association["track_id"]
            if key in self.existing:
                self.stats["duplicate_credit"] += 1
                continue
            edge = {"source": key[0], "target": key[2], "relation": key[1],
                    "artist_id": key[0], "song_id": key[2], "relation_type": key[1],
                    "source_system": "musicbrainz", "source_url": candidate["source_url"],
                    "source_record": candidate["source_record"],
                    "evidence": f"MusicBrainz {candidate['source_kind']} relation '{candidate['role']}' "
                                f"for artist {candidate['artist_mbid']}; recording {recording['id']}",
                    "evidence_type": candidate["source_kind"] + "_artist_relation",
                    "role": candidate["role"], "recording_mbid": recording["id"],
                    "recording_match_method": match_method, "identity_match_method": identity,
                    "match_confidence": confidence, "validation_status": "source_supported",
                    "storage_rights": "permitted_core_cc0"}
            self.new_edges.append(edge)
            self.existing.add(key)
            self.stats["credits_accepted"] += 1

    def process(self, association):
        self.stats["associations_attempted"] += 1
        local = self.records.get(association["track_id"])
        if not local:
            self.failures["missing_local_recording_metadata"] += 1
            return
        artist = self.nodes[association["artist_id"]]
        known_mbid = local.get("musicbrainz_recording_mbid")
        if known_mbid:
            recording = self.client.recording(known_mbid)
            match, method, confidence = self.match_recording(association, [recording])
            if match:
                self.stats["recording_matches"] += 1
                works = []
                for rel in recording.get("relations", []):
                    if rel.get("target-type") == "work" and rel.get("type") == "performance":
                        work_id = (rel.get("work") or {}).get("id")
                        if work_id:
                            works.append(self.client.work(work_id))
                candidates = self.extract_role_candidates(recording, works)
                self.stats["credit_candidates_found"] += len(candidates)
                self.materialize_role_edges(association, recording, candidates, method, confidence)
                return
        result = self.client.search(local["trackName"],
                                    None if artist.get("primary_role") == "producer" else artist["name"],
                                    duration_ms=local.get("trackTimeMillis"))
        self.stats["recording_searches"] += 1
        records = result.get("recordings", [])
        if result.get("count", result.get("recording-count", 0)) > len(records):
            self.failures["search_results_truncated"] += 1
            self.review.append({"artist_id": association["artist_id"], "song_id": association["track_id"],
                                "reason": "search_results_truncated", "validation_status": "unresolved"})
            return
        match, method, confidence = self.match_recording(association, records)
        if not match:
            self.failures[method] += 1
            self.review.append({"artist_id": association["artist_id"], "song_id": association["track_id"],
                                "reason": method, "validation_status": "unresolved"})
            return
        self.stats["recording_matches"] += 1
        recording, works = self.retrieve_credit_sources(match)
        candidates = self.extract_role_candidates(recording, works)
        self.stats["credit_candidates_found"] += len(candidates)
        if not candidates:
            self.failures["recording_without_explicit_roles"] += 1
        self.materialize_role_edges(association, recording, candidates, method, confidence)
