from vietmusicgraph.preprocessing.normalize import match_key


class CandidateRegistry:
    """ID-first identity registry; names select a candidate only when unique."""

    def __init__(self, seeds, historical_candidates=()):
        self.by_id = {}
        self.by_name = {}
        self.review = []
        for seed in seeds:
            self.add(seed)
        for candidate in historical_candidates:
            self.add(candidate, historical=True)

    def add(self, row, *, historical=False):
        aid = str(row.get("itunes_artist_id") or "").strip()
        if not aid.isdigit():
            return
        if aid in self.by_id:
            return
        data = dict(row)
        data["itunes_artist_id"] = aid
        data["candidate_status"] = (
            data.get("candidate_status")
            or data.get("identity_status")
            or ("prior_catalog_candidate" if historical else "identity_locked")
        )
        self.by_id[aid] = data
        for name in [data.get("name", ""), *(data.get("aliases") or "").split("|")]:
            if name.strip():
                self.by_name.setdefault(match_key(name), set()).add(aid)

    def resolve_name(self, name, *, track_artist_id=None):
        ids = self.by_name.get(match_key(name), set())
        if track_artist_id and str(track_artist_id) in ids:
            return self.by_id[str(track_artist_id)]
        if len(ids) == 1:
            return self.by_id[next(iter(ids))]
        self.review.append(
            {
                "name": name,
                "candidate_itunes_ids": sorted(ids),
                "candidate_status": "ambiguous" if ids else "unresolved",
            }
        )
        return None

    def by_wikipedia_url(self, url):
        if not url:
            return None
        matches = [row for row in self.by_id.values() if row.get("verified_wikipedia_url") == url]
        return matches[0] if len(matches) == 1 else None

    def low_g_candidates(self, adapter):
        found = {}
        for term in ("Low G", "LowG"):
            for row in adapter.search_artist(term):
                if row.get("artistId"):
                    found[str(row["artistId"])] = row
        return list(found.values())


def load_registry(seeds, locks, mappings):
    """Enforce reviewed IDs and rejected alternatives without selecting by name ranking."""
    seeds = [dict(row) for row in seeds]
    by_name = {match_key(row["name"]): row for row in seeds}
    if len(by_name) != len(seeds):
        raise ValueError("Seed registry names must be unique within the configuration")
    rejected = {
        (match_key(row["name"]), row["source_id"])
        for row in mappings
        if row["source_system"] == "itunes" and row["verification_status"] == "rejected"
    }
    anchors = [
        (row["name"], row["source_id"])
        for row in mappings
        if row["source_system"] == "itunes"
        and row["node_type"] == "Artist"
        and row["verification_status"] == "verified"
    ]
    anchors.extend((row["name"], row["itunes_artist_id"]) for row in locks)
    for name, identifier in anchors:
        key = match_key(name)
        if (key, identifier) in rejected or not identifier.isdigit():
            raise ValueError("Identity registry contains an invalid or rejected anchor")
        row = by_name.get(key)
        if row is None:
            row = {"name": name, "itunes_artist_id": identifier}
            by_name[key] = row
            seeds.append(row)
        elif row.get("itunes_artist_id") not in ("", identifier):
            raise ValueError("Seed identity conflicts with a reviewed anchor")
        row["itunes_artist_id"] = identifier
        row["identity_status"] = "identity_locked"
    for mapping in mappings:
        row = by_name.get(match_key(mapping["name"]))
        if (
            row
            and mapping["verification_status"] == "verified"
            and mapping.get("wikipedia_title")
            and mapping["source_id"] == row["itunes_artist_id"]
        ):
            row["verified_wikipedia_url"] = "https://vi.wikipedia.org/wiki/" + mapping[
                "wikipedia_title"
            ].replace(" ", "_")
    selected = [row for row in seeds if (match_key(row["name"]), row.get("itunes_artist_id")) not in rejected]
    ids = [row["itunes_artist_id"] for row in selected if row.get("itunes_artist_id")]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate external artist ID in the configured seed registry")
    registry = CandidateRegistry(selected)
    registry.locked_ids = {identifier for _, identifier in anchors}
    return registry
