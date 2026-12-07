"""MediaWiki API with bounded pagination, revision provenance and TTL cache."""

import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.ingestion.http import APIError, HTTPClient


@dataclass
class WikiPage:
    pageid: int
    title: str
    revid: int
    html: str
    source_url: str
    is_fixture: bool = False


def parse_page(data, *, fixture=False):
    page = data.get("parse", {})
    html = page.get("text")
    if isinstance(html, dict):
        html = html.get("*")
    if not all(isinstance(page.get(k), int) and page[k] > 0 for k in ["pageid", "revid"]):
        raise APIError("wiki_page_schema_error")
    if not isinstance(html, str) or not page.get("title"):
        raise APIError("wiki_html_schema_error")
    return WikiPage(
        page["pageid"],
        page["title"],
        page["revid"],
        html,
        f"https://vi.wikipedia.org/w/index.php?oldid={page['revid']}",
        fixture,
    )


class WikipediaClient:
    def __init__(
        self,
        *,
        api_url="https://vi.wikipedia.org/w/api.php",
        cache_dir=None,
        ttl=86400,
        http=None,
        user_agent=None,
    ):
        self.api_url, self.ttl = api_url, ttl
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.http = http or HTTPClient()
        self.user_agent = user_agent or os.getenv(
            "WIKIPEDIA_USER_AGENT", "VietMusicGraph/0.1 (local smoke diagnostic)"
        )

    def query(self, params, *, cache=True):
        params = {"format": "json", "formatversion": 2, "maxlag": 5, **params}
        key = hashlib.sha256(
            json.dumps([self.api_url, params], sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        path = self.cache_dir / f"{key}.json" if self.cache_dir else None
        if cache and path and path.exists() and time.time() - path.stat().st_mtime < self.ttl:
            try:
                return json.loads(path.read_text(encoding="utf-8"))["response"]
            except (ValueError, KeyError):
                path.unlink()
        for attempt in range(self.http.retries + 1):
            data = self.http.json("GET", self.api_url, params=params, headers={"User-Agent": self.user_agent})
            error = data.get("error")
            if not error:
                break
            if error.get("code") not in {"maxlag", "ratelimited"} or attempt == self.http.retries:
                raise APIError("wiki_" + str(error.get("code", "api_error")))
            self.http.sleep(min(self.http.max_wait, 2**attempt))
        if cache and path:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_json(
                path,
                {
                    "api_url": self.api_url,
                    "params": params,
                    "retrieved_at": time.time(),
                    "license": "Wikipedia attribution / CC BY-SA; consult page history",
                    "response": data,
                },
            )
        return data

    def page(self, title):
        page = parse_page(
            self.query({"action": "parse", "page": title, "prop": "text|revid", "redirects": 1})
        )
        # parse_page defaults to viwiki for historical fixtures; preserve the
        # correct revision URL when a program-specific adapter uses enwiki.
        if "en.wikipedia.org" in self.api_url:
            page.source_url = page.source_url.replace("vi.wikipedia.org", "en.wikipedia.org")
        return page

    def identity_candidate(self, title):
        data = self.query(
            {"action": "query", "titles": title, "redirects": 1, "prop": "pageprops|info", "inprop": "url"}
        )
        pages = data.get("query", {}).get("pages", [])
        return [
            {
                "title": p.get("title"),
                "pageid": p.get("pageid"),
                "url": p.get("fullurl"),
                "wikidata_qid": p.get("pageprops", {}).get("wikibase_item"),
                "disambiguation": "disambiguation" in p.get("pageprops", {}),
                "missing": "missing" in p,
                "verification_status": "pending",
            }
            for p in pages
        ]

    def category_members(self, category, *, max_items=50):
        # Discovery only; this method does not crawl artists or merge identities.
        params = {
            "action": "query",
            "list": "categorymembers",
            "cmtitle": category,
            "cmnamespace": 0,
            "cmlimit": 50,
        }
        seen, count = set(), 0
        while True:
            data = self.query(params)
            for item in data.get("query", {}).get("categorymembers", []):
                yield item
                count += 1
                if count >= max_items:
                    return
            continuation = data.get("continue")
            if not continuation:
                return
            marker = json.dumps(continuation, sort_keys=True)
            if marker in seen:
                raise APIError("wiki_pagination_loop")
            seen.add(marker)
            params.update(continuation)
