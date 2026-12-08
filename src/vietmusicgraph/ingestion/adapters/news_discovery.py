"""Rights-scoped entertainment RSS discovery. Persist article links only."""

from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

import requests

from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.preprocessing.text import MUSIC

from .music_text import USER_AGENT

FEEDS = {
    "Tuổi Trẻ": ("https://tuoitre.vn/giai-tri.rss", "https://tuoitre.vn/rss.htm"),
    "VnExpress": ("https://vnexpress.net/rss/giai-tri.rss", "https://vnexpress.net/rss"),
}


def parse_feed(body: bytes, host: str) -> list[str]:
    if b"<!DOCTYPE" in body.upper() or b"<!ENTITY" in body.upper():
        raise ValueError("Unexpected declarations in RSS")
    links = {}
    for row in ElementTree.fromstring(body).findall(".//item"):
        title = match_key(row.findtext("title", ""))
        link = urlsplit(row.findtext("link", ""))
        if (
            link.scheme == "https"
            and link.netloc == host
            and link.path
            and any(marker in title for marker in MUSIC)
        ):
            links[urlunsplit(("https", host, link.path, "", ""))] = None
    return list(links)


def discover_feeds(*, session=None):
    client = session or requests
    rows, discovered = [], []
    for name, (url, terms) in FEEDS.items():
        status = "metadata_only"
        observed, links = None, []
        try:
            with client.get(
                url, headers={"User-Agent": USER_AGENT}, timeout=(5, 12), allow_redirects=False, stream=True
            ) as response:
                observed = response.status_code
                if observed == 200:
                    data = bytearray()
                    for part in response.iter_content(chunk_size=16384):
                        data.extend(part)
                        if len(data) > 1_000_000:
                            raise ValueError("Feed exceeds parse limit")
                    links = parse_feed(bytes(data), urlsplit(url).hostname)
                else:
                    status = "feed_http_error"
        except requests.RequestException:
            status = "feed_unavailable"
        except (ElementTree.ParseError, ValueError):
            status = "feed_parse_error"
        rows.append(
            {
                "source": name,
                "feed": url,
                "terms": terms,
                "http_status": observed,
                "music_links": len(links),
                "status": status,
                "text_rights": "not_established",
            }
        )
        discovered.extend(
            {"source": name, "url": link, "usage": "discovery_only", "terms": terms} for link in links
        )
    return rows, discovered
