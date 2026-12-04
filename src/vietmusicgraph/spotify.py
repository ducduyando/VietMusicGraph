"""Official endpoints only. Diagnostics in memory; KG ingestion policy-blocked."""
import os
import re
import time
from urllib.parse import urlparse
from .http import APIError, HTTPClient
from .policy import require_spotify_graph_permission

BASE = "https://api.spotify.com/v1"


def spotify_id(value):
    if not re.fullmatch(r"[A-Za-z0-9]{22}", value):
        raise ValueError("Spotify ID must contain 22 base62 characters")
    return value


class SpotifyClient:
    def __init__(self, client_id=None, client_secret=None, token=None, http=None):
        self.client_id = client_id or os.getenv("SPOTIFY_CLIENT_ID", "")
        self.client_secret = client_secret or os.getenv("SPOTIFY_CLIENT_SECRET", "")
        self.token = token or os.getenv("SPOTIFY_ACCESS_TOKEN", "")
        self.expires_at = float("inf") if self.token else 0
        self.http = http or HTTPClient()

    def authenticate(self):
        if self.token and time.monotonic() < self.expires_at:
            return
        if not self.client_id or not self.client_secret:
            raise APIError("missing_credentials")
        response = self.http.json("POST", "https://accounts.spotify.com/api/token",
                                  auth=(self.client_id, self.client_secret), data={"grant_type": "client_credentials"})
        if not response.get("access_token") or not isinstance(response.get("expires_in"), (int, float)):
            raise APIError("token_schema_error")
        self.token = response["access_token"]
        self.expires_at = time.monotonic() + max(0, response["expires_in"] - 30)

    def _get(self, path, params=None):
        if path.startswith("https://"):
            parsed = urlparse(path)
            if parsed.scheme != "https" or parsed.netloc != "api.spotify.com" or not parsed.path.startswith("/v1/"):
                raise ValueError("Untrusted pagination URL")
            url = path
        elif path.startswith("/") and not path.startswith("//"):
            url = BASE + path
        else:
            raise ValueError("Invalid API path")
        self.authenticate()
        for attempt in range(2):
            try:
                return self.http.json("GET", url, params=params, headers={"Authorization": f"Bearer {self.token}"})
            except APIError as exc:
                if exc.status != 401 or attempt or not self.client_id or not self.client_secret:
                    raise
                self.token = ""
                self.authenticate()

    def artist(self, artist_id):
        data = self._get(f"/artists/{spotify_id(artist_id)}")
        if data.get("id") != artist_id or data.get("type") != "artist" or not data.get("name"):
            raise APIError("artist_schema_error")
        return data

    def pages(self, path, params=None, *, max_items=150):
        seen, count = set(), 0
        while path and count < max_items:
            if path in seen:
                raise APIError("pagination_loop")
            seen.add(path)
            data = self._get(path, params)
            if not isinstance(data.get("items"), list) or "next" not in data:
                raise APIError("paging_schema_error")
            for item in data["items"]:
                if not isinstance(item, dict):
                    raise APIError("item_schema_error")
                yield item
                count += 1
                if count >= max_items:
                    return
            path, params = data["next"], None

    def search_artists(self, query):
        # Candidates only. Never select the first match automatically.
        data = self._get("/search", {"q": query, "type": "artist", "limit": 10})
        if not isinstance(data.get("artists", {}).get("items"), list):
            raise APIError("search_schema_error")
        return data["artists"]["items"]

    def artist_albums(self, artist_id, *, max_items=3):
        return self.pages(f"/artists/{spotify_id(artist_id)}/albums",
                          {"include_groups": "album,single", "limit": 10, "market": "VN"}, max_items=max_items)

    def album_tracks(self, album_id, *, max_items=150):
        return self.pages(f"/albums/{spotify_id(album_id)}/tracks", {"limit": 50, "market": "VN"}, max_items=max_items)

    def collect_graph(self, *args, **kwargs):
        require_spotify_graph_permission()

    def capability_probe(self, verified_artist_id=None, verified_album_id=None):
        result = {}
        try:
            self.authenticate()
            result["authentication"] = "passed"
        except APIError as exc:
            return {"authentication": exc.category, "metadata_endpoints": "not_tested"}
        probes = {"artist": lambda: self.artist(verified_artist_id)} if verified_artist_id else {}
        if verified_artist_id:
            probes["artist_albums"] = lambda: list(self.artist_albums(verified_artist_id, max_items=1))
        if verified_album_id:
            probes["album_tracks"] = lambda: list(self.album_tracks(verified_album_id, max_items=1))
        for name, probe in probes.items():
            try:
                probe()  # Discard metadata, return only diagnostic status.
                result[name] = "passed"
            except APIError as exc:
                result[name] = exc.category
        result["rate_limiting"] = {**self.http.stats, "stress_test": "not_performed"}
        return result
