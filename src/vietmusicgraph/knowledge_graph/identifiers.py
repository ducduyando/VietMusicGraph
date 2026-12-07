import hashlib

from vietmusicgraph.preprocessing.normalize import match_key, normalize_name


def stable_id(prefix, *parts):
    value = "|".join(str(p) for p in parts)
    return prefix + ":" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def genre_name(raw):
    key = match_key(raw or "").strip()
    aliases = {
        "hip-hop/rap": "Hip-Hop/Rap",
        "hip hop/rap": "Hip-Hop/Rap",
        "hip hop": "Hip-Hop/Rap",
        "hip-hop": "Hip-Hop/Rap",
        "r&b/soul": "R&B/Soul",
        "r&b": "R&B/Soul",
        "pop": "Pop",
        "electronic": "Electronic",
        "rock": "Rock",
    }
    return aliases.get(key, normalize_name(raw or ""))
