"""Public iTunes /search + /lookup. No auth, no invented pagination or full catalog claim."""

import hashlib
import json
import logging
import time
from collections import Counter
from pathlib import Path

from vietmusicgraph.core.io import atomic_json, file_lock
from vietmusicgraph.ingestion.http import APIError, HTTPClient

log = logging.getLogger(__name__)
BASE = "https://itunes.apple.com"
# Explicit whitelist: artwork/preview URLs, audio and artwork bytes are never cached.
FIELDS = {
    "wrapperType",
    "kind",
    "artistId",
    "artistName",
    "artistType",
    "artistViewUrl",
    "collectionId",
    "collectionName",
    "collectionType",
    "collectionArtistId",
    "collectionArtistName",
    "collectionViewUrl",
    "trackId",
    "trackName",
    "trackViewUrl",
    "trackCount",
    "trackNumber",
    "discNumber",
    "discCount",
    "trackTimeMillis",
    "releaseDate",
    "country",
    "primaryGenreName",
    "primaryGenreId",
    "isrc",
}


class RateLimiter:
    """Shared process lock and spacing. At most 15 attempts per minute, including retries."""

    def __init__(self, state_file, *, requests_per_minute=15, now=time.time, sleep=time.sleep):
        if not 1 <= requests_per_minute <= 15:
            raise ValueError("iTunes rate must be between 1 and 15 requests/minute")
        self.path = Path(state_file)
        self.interval = 60 / requests_per_minute + 0.1
        self.now, self.sleep = now, sleep

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with file_lock(self.path.with_suffix(".lock")), self.path.open("a+", encoding="utf-8") as file:
            file.seek(0)
            try:
                previous = float(file.read() or "0")
            except ValueError:
                previous = 0
            # A clock moving backwards fails closed instead of producing a burst.
            while previous and self.now() < previous + self.interval:
                wait = min(30, previous + self.interval - self.now())
                log.info("API rate limit: waiting %.1fs", wait)
                self.sleep(wait)
            file.seek(0)
            file.truncate()
            file.write(str(self.now()))
            file.flush()


class ITunesAdapter:
    def __init__(
        self,
        *,
        session=None,
        http=None,
        limiter=None,
        cache_dir=None,
        checkpoint=None,
        policy=None,
        timeout=8,
        retries=2,
        request_budget=60,
        ttl=3600,
        limit=50,
    ):
        if not 1 <= limit <= 200:
            raise ValueError("iTunes limit must be in 1..200")
        self.policy, self.ttl, self.limit = policy, ttl, limit
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.checkpoint = Path(checkpoint) if checkpoint else None
        self.last_receipt = {}
        self.limiter = limiter or RateLimiter(Path("data/cache/itunes-rate.state"))
        if http is None:
            session = session or __import__("requests").Session()
            session.auth = None
            session.headers.pop("Authorization", None)
            http = HTTPClient(
                session=session,
                timeout=timeout,
                retries=retries,
                request_budget=request_budget,
                before_request=self.limiter.acquire,
            )
        self.http = http
        if self.cache_dir:
            self.purge_expired()

    def purge_expired(self):
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            for path in self.cache_dir.glob("*.json"):
                try:
                    entry = json.loads(path.read_text(encoding="utf-8"))
                    if (
                        entry.get("usage") == "temporary_discovery_only_not_KG"
                        and entry["expires_at"] <= time.time()
                    ):
                        path.unlink(missing_ok=True)
                except (OSError, AttributeError, ValueError, KeyError, TypeError):
                    continue

    def _receipt(self, key, params, *, count=None, status="completed", expires_at=None, resumed=False):
        safe_params = {k: v for k, v in params.items() if k != "id"}
        self.last_receipt = {
            "query_key": key,
            "params": safe_params,
            "status": status,
            "result_count": count,
            "expires_at": expires_at,
            "resumed_from_cache": resumed,
            "observed_at": time.time(),
        }
        if self.checkpoint:
            self.checkpoint.parent.mkdir(parents=True, exist_ok=True)
            previous = (
                json.loads(self.checkpoint.read_text(encoding="utf-8")) if self.checkpoint.exists() else {}
            )
            tasks = previous.get("tasks", {})
            tasks[key] = self.last_receipt
            previous = {
                "tasks": tasks,
                "completed_tasks": sum(v["status"] == "completed" for v in tasks.values()),
            }
            atomic_json(self.checkpoint, previous)

    def _query(self, endpoint, params):
        if endpoint not in {"/search", "/lookup"}:
            raise ValueError("Unsupported iTunes endpoint")
        if self.policy:
            self.policy.require("itunes", "catalog_memory")
        params = {"country": "VN", "limit": self.limit, **params}
        # A cache written with an older field allowlist may have dropped genre
        # or ISRC; include the schema in the key so it cannot masquerade as new data.
        key = hashlib.sha256(
            json.dumps([endpoint, params, sorted(FIELDS)], sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        path = self.cache_dir / (key + ".json") if self.cache_dir else None
        if path and path.exists():
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
                if (
                    self.policy
                    and self.policy.permitted("itunes", "temporary_cache")
                    and cached["expires_at"] > time.time()
                ):
                    self._receipt(
                        key,
                        params,
                        count=len(cached["results"]),
                        expires_at=cached["expires_at"],
                        resumed=True,
                    )
                    return [{k: v for k, v in r.items() if k in FIELDS} for r in cached["results"]]
            except (OSError, ValueError, KeyError, TypeError):
                pass
        try:
            data = self.http.json("GET", BASE + endpoint, params=params)
            if not isinstance(data.get("resultCount"), int) or not isinstance(data.get("results"), list):
                raise APIError("itunes_schema_error")
            if data["resultCount"] != len(data["results"]) or any(
                not isinstance(r, dict) for r in data["results"]
            ):
                raise APIError("itunes_count_schema_error")
            records = [{k: v for k, v in r.items() if k in FIELDS} for r in data["results"]]
        except APIError as exc:
            self._receipt(key, params, status=exc.category)
            raise
        expires = time.time() + self.ttl
        if path and self.policy and self.policy.permitted("itunes", "temporary_cache"):
            atomic_json(
                path, {"expires_at": expires, "usage": "temporary_discovery_only_not_KG", "results": records}
            )
        self._receipt(key, params, count=len(records), expires_at=expires)
        return records

    @staticmethod
    def _id(value):
        if not str(value).isdigit():
            raise ValueError("Numeric iTunes ID required")
        return str(value)

    def search_artist(self, name):
        return self._query("/search", {"term": name, "media": "music", "entity": "musicArtist"})

    def save_matching_proposals(self, artist_receipt, proposals):
        """Keep ID/name ranking only in the same expiring discovery boundary."""
        if not self.cache_dir or not self.policy or not self.policy.permitted("itunes", "temporary_cache"):
            return
        expires = artist_receipt.get("expires_at")
        if not expires or expires <= time.time():
            return
        path = self.cache_dir / (artist_receipt["query_key"] + ".review.json")
        path.write_text(
            json.dumps(
                {
                    "expires_at": expires,
                    "usage": "temporary_matching_suggestions_not_verified_facts",
                    "proposals": proposals,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def search_songs(self, query):
        return self._query("/search", {"term": query, "media": "music", "entity": "song"})

    def search_albums(self, query, *, country="VN"):
        return self._query(
            "/search", {"term": query, "media": "music", "entity": "album", "country": country}
        )

    def lookup_artist(self, artist_id):
        return self._query("/lookup", {"id": self._id(artist_id)})

    def lookup_artist_songs(self, artist_id, limit=None, *, country="VN"):
        if limit is not None and not 1 <= int(limit) <= 200:
            raise ValueError("iTunes lookup limit must be in 1..200")
        return self._query(
            "/lookup",
            {
                "id": self._id(artist_id),
                "entity": "song",
                "country": country,
                **({"limit": int(limit)} if limit else {}),
            },
        )

    def lookup_artist_albums(self, artist_id, limit=None, *, country="VN"):
        if limit is not None and not 1 <= int(limit) <= 200:
            raise ValueError("iTunes lookup limit must be in 1..200")
        return self._query(
            "/lookup",
            {
                "id": self._id(artist_id),
                "entity": "album",
                "country": country,
                **({"limit": int(limit)} if limit else {}),
            },
        )

    def lookup_album(self, collection_id, limit=None, *, country="VN"):
        if limit is not None and not 1 <= int(limit) <= 200:
            raise ValueError("iTunes lookup limit must be in 1..200")
        return self._query(
            "/lookup",
            {
                "id": self._id(collection_id),
                "entity": "song",
                "country": country,
                **({"limit": int(limit)} if limit else {}),
            },
        )


iTunesAdapter = ITunesAdapter


class PriorityStorefrontAdapter:
    """Use US only if a user-locked profile has no VN catalog results."""

    def __init__(self, delegate, locked_ids):
        self.delegate = delegate
        self.locked_ids = set(locked_ids)
        self.fallbacks = Counter()

    @staticmethod
    def _has_records(rows, wrapper):
        return any(row.get("wrapperType") == wrapper for row in rows)

    def lookup_artist_songs(self, aid, limit=200):
        rows = self.delegate.lookup_artist_songs(aid, limit=limit, country="VN")
        if str(aid) in self.locked_ids and not self._has_records(rows, "track"):
            self.fallbacks["artist_songs_us"] += 1
            return self.delegate.lookup_artist_songs(aid, limit=limit, country="US")
        return rows

    def lookup_artist_albums(self, aid, limit=200):
        rows = self.delegate.lookup_artist_albums(aid, limit=limit, country="VN")
        if str(aid) in self.locked_ids and not self._has_records(rows, "collection"):
            self.fallbacks["artist_albums_us"] += 1
            return self.delegate.lookup_artist_albums(aid, limit=limit, country="US")
        return rows

    def lookup_album(self, cid, limit=200):
        rows = self.delegate.lookup_album(cid, limit=limit, country="VN")
        if not self._has_records(rows, "track"):
            self.fallbacks["album_tracklist_us"] += 1
            return self.delegate.lookup_album(cid, limit=limit, country="US")
        return rows
