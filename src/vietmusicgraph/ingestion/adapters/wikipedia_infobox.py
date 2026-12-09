"""Extract structured Wikipedia artist fields with cell-level provenance."""

import re
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from vietmusicgraph.preprocessing.normalize import accentless_candidate_key
from vietmusicgraph.preprocessing.text import normalize_text

FIELDS = {
    "genre": ("dong nhac", "the loai", "the loai am nhac", "phong cach am nhac"),
    "label": ("hang dia", "hang thu am", "hang ghi am"),
    "occupation": ("nghe nghiep", "cong viec", "vai tro am nhac"),
    "group": ("nhom nhac", "ban nhac", "thanh vien cua", "nhom tung tham gia"),
    "management": ("cong ty quan ly", "don vi quan ly", "dai dien quan ly"),
}
LOOKUP = {alias: field for field, aliases in FIELDS.items() for alias in aliases}


def _linked_title(href):
    url = urlsplit(href)
    if url.netloc not in {"", "vi.wikipedia.org"} or not url.path.startswith("/wiki/"):
        return None
    title = unquote(url.path[len("/wiki/") :]).replace("_", " ")
    return title if title and ":" not in title else None


def article_links(html):
    """Return link targets for exact, visible labels in article prose."""
    soup = BeautifulSoup(html, "html.parser")
    targets = {}
    for a in soup.select("p a[href]"):
        title = _linked_title(a["href"])
        surface = normalize_text(a.get_text(" ", strip=True))
        if title and surface:
            targets.setdefault(surface, set()).add(title)
    return {surface: next(iter(links)) for surface, links in targets.items() if len(links) == 1}


def artist_infobox(html):
    soup = BeautifulSoup(html, "html.parser")
    for box in soup.select("table.infobox"):
        for tag in box.select(".reference, .mw-editsection, sup, style"):
            tag.decompose()
        for row in box.find_all("tr"):
            if row.find_parent("table") is not box:
                continue
            cells = row.find_all(["td", "th"], recursive=False)
            if len(cells) != 2:
                continue
            label = normalize_text(cells[0].get_text(" ", strip=True))
            if (field := LOOKUP.get(accentless_candidate_key(label))) is None:
                continue
            cell = cells[1]
            raw = normalize_text(cell.get_text(" ", strip=True))
            for tag in cell.find_all("br"):
                tag.replace_with("\n")
            for tag in cell.find_all("li"):
                tag.insert_before("\n")
                tag.insert_after("\n")
            links = {
                normalize_text(a.get_text(" ", strip=True)): title
                for a in cell.find_all("a", href=True)
                if (title := _linked_title(a["href"]))
            }
            for item in re.split(r"[\n;,]+|\s+[·•/]\s+", cell.get_text()):
                if not (value := normalize_text(item)):
                    continue
                year = re.search(r"\s*[（(]((?:19|20)\d{2})(?:\s*[–—-]\s*((?:19|20)\d{2}|nay))?[)）]$", value)
                name = value[: year.start()].strip() if year else value
                if name in {"–", "-", "—"} or not name:
                    continue
                yield {
                    "field": field,
                    "field_label": label,
                    "raw_value": raw,
                    "value": name,
                    "wiki_title": links.get(name),
                    "start_year": year[1] if year else None,
                    "end_year": year[2] if year and year[2] != "nay" else None,
                    "period_open": bool(year and year[2] == "nay"),
                }
