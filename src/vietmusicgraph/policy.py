"""Fail closed for the requested Spotify-derived research database."""
CHECKED_ON = "2026-11-04"
POLICY_URL = "https://developer.spotify.com/policy"
TERMS_URL = "https://developer.spotify.com/terms"
SPOTIFY_GRAPH_REASON = (
    "STOP: Spotify Developer Policy III.13 restricts analysis of Spotify Content; "
    "Developer Terms IV.3 restrict persistent storage/aggregation/databases and caching. "
    "The requested research KG has no documented applicable permission. "
    "Live Spotify graph ingestion and raw persistence are disabled."
)


class PolicyBlocked(RuntimeError):
    pass


def require_spotify_graph_permission():
    # Deliberately no env/CLI acceptance toggle. Reassess actual granted rights first.
    raise PolicyBlocked(SPOTIFY_GRAPH_REASON)
