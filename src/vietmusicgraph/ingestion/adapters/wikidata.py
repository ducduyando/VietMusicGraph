"""Wikidata + Vietnamese Wikipedia identity and explicit relation adapter."""

import hashlib
import json
import re
import time
from pathlib import Path

from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.ingestion.adapters.wikipedia import WikipediaClient
from vietmusicgraph.ingestion.http import APIError, HTTPClient

WD_API = "https://www.wikidata.org/w/api.php"


class WikipediaWikidataAdapter:
    def __init__(self, *, http=None, user_agent=None, cache_dir=None, max_requests=100):
        self.http = http or HTTPClient()
        self.wikipedia = WikipediaClient(http=self.http, user_agent=user_agent, cache_dir=cache_dir)
        self.user_agent = self.wikipedia.user_agent
        self.wikidata_cache_dir = Path(cache_dir) / "wikidata" if cache_dir else None
        self.requests, self.max_requests = 0, max_requests
        self.wikidata_requests = 0
        self.wikipedia_requests = 0
        self.wikidata_cache_hits = 0

    def _wd(self, params):
        params = {"format": "json", "maxlag": 5, **params}
        path = None
        if self.wikidata_cache_dir:
            key = hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            path = self.wikidata_cache_dir / f"{key}.json"
            if path.exists() and time.time() - path.stat().st_mtime < 86400:
                try:
                    cached = json.loads(path.read_text(encoding="utf-8"))
                    data = cached["response"]
                    if isinstance(data, dict) and "error" not in data:
                        self.wikidata_cache_hits += 1
                        return data
                except (ValueError, KeyError, OSError):
                    pass
        if self.requests >= self.max_requests:
            raise APIError("pilot_request_budget_exhausted")
        self.requests += 1
        self.wikidata_requests += 1
        for attempt in range(self.http.retries + 1):
            data = self.http.json("GET", WD_API, params=params, headers={"User-Agent": self.user_agent})
            if "error" not in data:
                if path:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    atomic_json(path, {"retrieved_at": time.time(), "license": "CC0", "response": data})
                return data
            code = data["error"].get("code", "api_error")
            if code not in {"maxlag", "ratelimited"} or attempt == self.http.retries:
                raise APIError("wikidata_" + str(code))
            self.http.sleep(min(self.http.max_wait, 2**attempt))

    def search_identities(self, name, *, max_items=5, language="vi"):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Wikidata search requires a non-empty term")
        name = name.strip()
        if language not in {"vi", "en"}:
            raise ValueError("Unsupported identity search language")
        data = self._wd(
            {
                "action": "wbsearchentities",
                "search": name,
                "language": language,
                "uselang": language,
                "limit": min(50, max_items),
            }
        )
        if not isinstance(data.get("search"), list):
            raise APIError("wikidata_search_schema_error")
        return [
            {
                "id": r["id"],
                "name": r.get("label", ""),
                "description": r.get("description", ""),
                "source_system": "wikidata",
                "source_url": f"https://www.wikidata.org/wiki/{r['id']}",
            }
            for r in data["search"][:max_items]
        ]

    def search_artist(self, name, aliases=()):
        candidates = {}
        queries = list(
            dict.fromkeys(q.strip() for q in [name, *aliases] if isinstance(q, str) and q.strip())
        )[:3]
        for query in queries:
            for candidate in self.search_identities(query):
                candidates[candidate["id"]] = candidate
        return list(candidates.values())

    def get_wikidata_entity(self, qid):
        return self.entity(qid)

    def get_wikipedia_page(self, title):
        return self.wikipedia_page(title)

    def entity(self, qid):
        if not re.fullmatch(r"Q[1-9][0-9]*", qid):
            raise ValueError("Invalid QID")
        data = self._wd(
            {
                "action": "wbgetentities",
                "ids": qid,
                "props": "info|labels|descriptions|aliases|claims|sitelinks",
                "languages": "vi|en",
            }
        )
        entity = data.get("entities", {}).get(qid)
        if (
            not entity
            or "missing" in entity
            or not isinstance(entity.get("claims"), dict)
            or not entity.get("lastrevid")
        ):
            raise APIError("wikidata_entity_schema_error")
        return entity

    def entities(self, qids):
        """Fetch up to 50 Wikidata items per request for bounded discovery."""
        ids = list(dict.fromkeys(qids))
        if not ids:
            return {}
        if len(ids) > 50 or any(not re.fullmatch(r"Q[1-9][0-9]*", qid) for qid in ids):
            raise ValueError("Expected at most 50 valid QIDs")
        data = self._wd(
            {
                "action": "wbgetentities",
                "ids": "|".join(ids),
                "props": "info|labels|claims",
                "languages": "vi|en",
            }
        )
        entities = data.get("entities")
        if not isinstance(entities, dict):
            raise APIError("wikidata_entities_schema_error")
        return {
            qid: entity
            for qid, entity in entities.items()
            if qid in ids and "missing" not in entity and isinstance(entity.get("claims"), dict)
        }

    def aliases(self, qid):
        entity = self.entity(qid)
        return [a["value"] for values in entity.get("aliases", {}).values() for a in values]

    def wikipedia_candidates(self, title):
        self._budget()
        return [
            candidate
            for candidate in self.wikipedia.identity_candidate(title)
            if not candidate.get("missing")
        ]

    def wikipedia_page(self, title):
        self._budget()
        return self.wikipedia.page(title)

    def _budget(self):
        if self.requests >= self.max_requests:
            raise APIError("pilot_request_budget_exhausted")
        self.requests += 1
        self.wikipedia_requests += 1

    def referenced_urls(self, html):
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        # Return source links for review; do not automatically scrape external sites.
        return sorted(
            {
                a["href"]
                for a in soup.select(".references a.external[href]")
                if a["href"].startswith("https://")
            }
        )
