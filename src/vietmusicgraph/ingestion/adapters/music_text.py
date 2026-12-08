"""Revisioned Vietnamese Wikipedia source and metadata-only external discovery."""

from dataclasses import dataclass
import re
from urllib.parse import quote, unquote, urlsplit

from bs4 import BeautifulSoup

from .wikipedia import WikiPage, WikipediaClient

WIKI = "https://vi.wikipedia.org"
SOURCE_RIGHTS = "CC-BY-SA-4.0_attribution_and_share_alike"
USER_AGENT = "VietMusicGraphResearch/0.3 (https://github.com/ducduyando/VietMusicGraph)"


def page_title(value: str) -> str:
    value = value.strip()
    if value.startswith("https://"):
        parts = urlsplit(value)
        if parts.hostname != "vi.wikipedia.org" or not parts.path.startswith("/wiki/"):
            raise ValueError("Expected a Vietnamese Wikipedia article URL")
        value = unquote(parts.path.removeprefix("/wiki/"))
    return " ".join(value.replace("_", " ").split())


def article_url(title: str) -> str:
    return WIKI + "/wiki/" + quote(title.replace(" ", "_"), safe="()")


@dataclass
class WikimediaTextSource:
    client: WikipediaClient

    def fetch(self, title: str) -> WikiPage:
        return self.client.page(page_title(title))

    def search(self, query: str, *, limit: int = 6) -> list[str]:
        response = self.client.query(
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srnamespace": 0,
                "srlimit": limit,
                "srprop": "",
            }
        )
        return [row["title"] for row in response.get("query", {}).get("search", [])]

    @staticmethod
    def links(page: WikiPage) -> list[tuple[int, str]]:
        soup = BeautifulSoup(page.html, "html.parser")
        result = {}
        for anchor in soup.select("p a[href], table.wikitable a[href], table.infobox a[href]"):
            href = anchor["href"]
            if not href.startswith("/wiki/") or ":" in href or "#" in href:
                continue
            title = page_title(WIKI + href)
            score = 0
            key = title.casefold()
            if any(
                marker in key
                for marker in ("(bài hát", "(album", "(ca sĩ", "(rapper", "(nhóm nhạc", "(mùa", "(nhạc sĩ")
            ):
                score += 10
            if re.search(r"rap việt|anh trai|em xinh|king of rap|đĩa nhạc|ca khúc|nhạc sĩ", key):
                score += 5
            if anchor.find_parent("table") and any(c in "ăâđêôơưáàảãạếệốộ" for c in key):
                score += 2
            if score:
                result[title] = max(result.get(title, 0), score)
        return sorted(((value, key) for key, value in result.items()), key=lambda row: (-row[0], row[1]))
