"""Conservative recording, release and title-credit rules for catalog pilots."""

import re

from vietmusicgraph.preprocessing.normalize import match_key

FEATURE = re.compile(r"\(\s*(?:ft\.|feat\.|featuring\b)\s*([^()]+?)\s*\)", re.IGNORECASE)
SEPARATOR = re.compile(r"\s*(?:,|;|&|\+|\bx\b|\band\b|\bvà\b)\s*", re.IGNORECASE)


def release_kind(collection, tracks=None):
    """A one-track collection is a Song release, not an Album node."""
    declared = collection.get("trackCount")
    try:
        declared = int(declared) if declared is not None else None
    except (TypeError, ValueError):
        declared = None
    actual = None
    if tracks is not None:
        actual = len(
            {
                str(t["trackId"])
                for t in tracks
                if t.get("wrapperType") == "track"
                and t.get("kind") == "song"
                and t.get("trackId")
                and str(t.get("collectionId")) == str(collection.get("collectionId"))
            }
        )
    if str(collection.get("collectionType", "")).casefold() == "single":
        return "unknown" if (declared and declared > 1) or (actual and actual > 1) else "single"
    if actual == 1 and declared in (None, 1):
        return "single"
    if actual is not None and actual > 1:
        return "multi_track"
    if declared == 1:
        return "single"
    if declared is not None and declared > 1:
        return "multi_track"
    return "unknown"


def featured_names(track_title):
    """Explicit bracketed ft./feat. notation only; output needs identity review."""
    names = []
    for block in FEATURE.findall(track_title or ""):
        for part in SEPARATOR.split(block):
            name = part.strip()
            if name and match_key(name) not in {match_key(x) for x in names}:
                names.append(name)
    return names


def unique_seed_match(name, seeds):
    key = match_key(name)
    matches = [
        seed
        for seed in seeds
        if key
        in {
            match_key(x)
            for x in [seed.get("name", ""), *(seed.get("aliases", "") or "").split("|")]
            if x.strip()
        }
    ]
    return matches[0] if len(matches) == 1 else None
