"""Official Apple Music catalog adapter. Responses remain in process memory."""
import os
import re
from urllib.parse import urljoin, urlparse
from .http import APIError, HTTPClient
from .usage import UsagePolicy

BASE = "https://api.music.apple.com"


class AppleMusicAdapter:
    source_system = "apple_music"

    def __init__(self, *, token=None, storefront="vn", http=None, policy=None, max_requests=100):
        if storefront != "vn":
            raise ValueError("Experimental adapter is limited to the VN storefront")
        self.token = token if token is not None else os.getenv("APPLE_MUSIC_DEVELOPER_TOKEN", "")
        self.storefront = storefront
        self.http = http or HTTPClient()
        self.policy = policy or UsagePolicy({})
        self.max_requests, self.requests = max_requests, 0

    def _url(self, path):
        url = urljoin(BASE, path)
        parsed = urlparse(url)
        # Never forward developer tokens to another host, storefront or API family.
        if parsed.scheme != "https" or parsed.netloc != "api.music.apple.com" or parsed.fragment:
            raise ValueError("Untrusted Apple pagination URL")
        if not parsed.path.startswith("/v1/catalog/vn/") and parsed.path != "/v1/storefronts/vn":
            raise ValueError("Endpoint outside the allowed pilot catalog")
        if ".." in parsed.path or "%" in parsed.path:
            raise ValueError("Unsafe API path")
        return url

    def _get(self, path, params=None, *, diagnostic=False):
        url = self._url(path)
        if not diagnostic:
            self.policy.require(self.source_system, "catalog_memory")
        if not self.token:
            raise APIError("missing_developer_token")
        if self.requests >= self.max_requests:
            raise APIError("pilot_request_budget_exhausted")
        self.requests += 1
        response = self.http.json("GET", url, params=params, headers={"Authorization": f"Bearer {self.token}"})
        if "errors" in response:
            raise APIError("apple_api_error")
        return response

    @staticmethod
    def _id(value):
        if not re.fullmatch(r"[0-9]+", str(value)):
            raise ValueError("Catalog resource ID must be numeric")
        return str(value)

    def probe(self):
        """Minimal auth/schema diagnostic; discard storefront metadata immediately."""
        try:
            data = self._get("/v1/storefronts/vn", diagnostic=True)
            if not isinstance(data.get("data"), list) or not any(x.get("id") == "vn" for x in data["data"]):
                raise APIError("storefront_schema_error")
            return {"status": "authenticated_storefront_probe_passed", "catalog_endpoints": "not_yet_tested"}
        except APIError as exc:
            return {"status": exc.category, "http_status": exc.status, "catalog_endpoints": "not_tested"}

    def _pages(self, path, params=None, *, search_type=None, max_items=25):
        if max_items < 1:
            return
        visited, yielded = set(), 0
        while path and yielded < max_items:
            url = self._url(path)
            if url in visited:
                raise APIError("pagination_loop")
            visited.add(url)
            data = self._get(path, params)
            collection = data.get("results", {}).get(search_type, {}) if search_type else data
            if not isinstance(collection.get("data"), list):
                raise APIError("apple_collection_schema_error")
            for resource in collection["data"]:
                if not isinstance(resource, dict) or not resource.get("id") or not resource.get("type"):
                    raise APIError("apple_resource_schema_error")
                yield resource
                yielded += 1
                if yielded >= max_items:
                    return
            following = collection.get("next")
            path, params = urljoin(url, following) if following else None, None
            # A search 'next' may become a normal resource collection.
            if path and search_type and "/search" not in path:
                search_type = None

    def search(self, term, resource_type="artists", *, max_items=5):
        if resource_type not in {"artists", "albums", "songs"}:
            raise ValueError("Unsupported catalog search type")
        return self._pages("/v1/catalog/vn/search", {"term": term, "types": resource_type, "limit": min(25, max_items)},
                           search_type=resource_type, max_items=max_items)

    def search_artists(self, term, *, max_items=5):
        return self.search(term, "artists", max_items=max_items)

    def artist(self, artist_id):
        data = self._get(f"/v1/catalog/vn/artists/{self._id(artist_id)}")
        items = data.get("data")
        if not isinstance(items, list) or len(items) != 1 or items[0].get("id") != str(artist_id) or items[0].get("type") != "artists":
            raise APIError("apple_artist_schema_error")
        return items[0]

    def artist_catalog(self, artist_id, *, max_items=2):
        return self._pages(f"/v1/catalog/vn/artists/{self._id(artist_id)}/albums", {"limit": min(25, max_items)}, max_items=max_items)

    def album_tracklist(self, album_id, *, max_items=25):
        return self._pages(f"/v1/catalog/vn/albums/{self._id(album_id)}/tracks", {"limit": min(100, max_items)}, max_items=max_items)

    def catalog_coverage(self, artist_id, *, max_albums=2, max_tracks=25):
        """Counts only, bounded sample; no persistence. Never infer performer roles."""
        albums = list(self.artist_catalog(artist_id, max_items=max_albums))
        songs = set()
        for album in albums:
            for track in self.album_tracklist(album["id"], max_items=max_tracks):
                if track["type"] == "songs":
                    songs.add(track["id"])
        return {"sampled_albums": len(albums), "unique_sampled_songs": len(songs),
                "complete_catalog": False, "metadata_persisted": False}
