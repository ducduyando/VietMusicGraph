"""Resolve citations in Wikipedia paragraphs without following external links."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from vietmusicgraph.preprocessing.career_sections import section_kind
from vietmusicgraph.preprocessing.text import normalize_text

TRACKING = {"fbclid", "gclid", "ref", "c", "pid", "from", "source"}


def canonical_url(value):
    url = urlsplit(value)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
        return None
    host = url.hostname.casefold().removeprefix("www.")
    query = [
        (k, v)
        for k, v in parse_qsl(url.query)
        if not k.casefold().startswith(("utm_", "af_")) and k.casefold() not in TRACKING
    ]
    return urlunsplit(("https", host, url.path.rstrip("/") or "/", urlencode(sorted(query)), ""))


def related_citations(html):
    soup = BeautifulSoup(html, "html.parser")
    notes = {element["id"]: element for element in soup.select('[id^="cite_note"]')}
    headings = {}
    for tag in soup.find_all(["h2", "h3", "h4", "p", "li", "tr"]):
        if tag.find_parent(class_=["infobox", "reflist", "navbox"]):
            continue
        if tag.name in {"h2", "h3", "h4"}:
            level = int(tag.name[1])
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = normalize_text(tag.get_text(" ", strip=True))
            continue
        if tag.find_parent(["p", "li", "tr"]):
            continue
        for marker in tag.select('sup.reference a[href^="#"], a[href^="#cite_note"]'):
            note = notes.get(marker["href"].removeprefix("#"))
            if note is None:
                continue
            for link in note.select('a[href^="http"]'):
                url = canonical_url(link["href"])
                if not url:
                    continue
                yield {
                    "url": url,
                    "citation_title": normalize_text(link.get_text(" ", strip=True)),
                    "note_id": note["id"],
                    "section_kind": section_kind(list(headings.values())),
                    "section_hierarchy": list(headings.values()),
                    "local_context": normalize_text(tag.get_text(" ", strip=True)),
                }
