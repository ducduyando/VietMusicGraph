"""Program-scoped extraction from explicit season tables.

The parser emits source candidates. It never treats a name mentioned in prose
as a contestant or a title in a discography as a competition performance.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from vietmusicgraph.ingestion.adapters.competition_tables import _table_grid
from vietmusicgraph.ingestion.adapters.wikipedia import parse_page
from vietmusicgraph.ingestion.http import APIError
from vietmusicgraph.preprocessing.normalize import accentless_candidate_key


@dataclass(frozen=True)
class ProgramSpec:
    cast_headings: tuple[str, ...]
    cast_headers: tuple[str, ...]
    stage_pattern: str
    song_headers: tuple[str, ...]
    performer_headers: tuple[str, ...]
    team_headers: tuple[str, ...] = ("doi", "nha", "team", "nhom")
    cast_context_headers: tuple[str, ...] = ()


SPECS = {
    "King of Rap": ProgramSpec(
        ("thi sinh", "danh sach thi sinh"),
        ("thi sinh", "rapper"),
        r"(?:vong|bang dau|round)\s*([\w -]{1,35})",
        ("bai hat", "ca khuc", "tiet muc", "song"),
        ("thi sinh", "nghe si bieu dien", "rapper", "performers"),
    ),
    "Anh Trai Say Hi": ProgramSpec(
        ("danh sach anh trai",),
        ("anh trai", "nghe si"),
        r"live\s*stage\s*(\d+)",
        ("bai hat bieu dien", "bai hat", "song"),
        ("thanh vien", "anh trai", "performers"),
        cast_context_headers=("nghe nghiep", "occupation", "nam sinh"),
    ),
    "Anh Trai Vượt Ngàn Chông Gai": ProgramSpec(
        ("danh sach anh tai", "danh sach thi sinh", "participants", "list of talented brothers"),
        ("anh tai", "nghe si", "participants", "talented brother"),
        r"(?:cong dien\s*(\d+)|\b(first|second|third|fourth|fifth)\s+performance\s+round)",
        ("bai hat", "ca khuc", "tiet muc", "song", "performance song", "performing song", "performing songs"),
        ("thanh vien", "anh tai", "performers", "members"),
        team_headers=("doi", "nha", "team", "nhom", "houses", "house's name", "alliance"),
        cast_context_headers=("nghe nghiep", "occupation", "nam sinh", "year of birth"),
    ),
    "Em Xinh Say Hi": ProgramSpec(
        ("danh sach em xinh", "contestants"),
        ("em xinh", "nghe si", "contestants"),
        r"live\s*stage\s*(\d+)|livestage\s*(\d+)",
        ("bai hat", "song", "ca khuc"),
        ("thanh vien", "em xinh", "performers"),
        cast_context_headers=("nghe nghiep", "occupation", "nam sinh"),
    ),
}


def _label(value):
    clean = re.sub(r'["“”«»]', "", value or "")
    return accentless_candidate_key(clean).strip()


def _heading_for(table):
    h = table.find_previous(["h2", "h3", "h4"])
    return _label(h.get_text(" ", strip=True)) if h else ""


def _column(label, options):
    return any(label == token or label.startswith(token + " ") for token in options)


def _header(rows, wanted):
    for row_index, row in rows[:8]:
        labels = {
            col: _label(cell.get_text(" ", strip=True))
            for col, (cell, origin) in row.items()
            if origin == row_index
        }
        found = {
            key: next((col for col, label in labels.items() if _column(label, tokens)), None)
            for key, tokens in wanted.items()
        }
        if (
            all(found.get(key) is not None for key in ("name",) if key in wanted)
            and ("song" not in wanted or found.get("song") is not None)
            and ("performer" not in wanted or found.get("performer") is not None)
        ):
            return row_index, found
    return None


def _people(cell):
    people = []
    for a in cell.find_all("a", href=True):
        href = a.get("href", "")
        if not href.startswith("/wiki/") or ":" in href.removeprefix("/wiki/"):
            continue
        name = a.get_text(" ", strip=True)
        title = a.get("title") or href.removeprefix("/wiki/").replace("_", " ")
        if name and len(name) <= 80:
            people.append({"name": name, "wiki_title": title})
    if people:
        return list({(x["name"], x["wiki_title"]): x for x in people}.values())
    text = re.sub(r"\[\s*vi\s*\]", "", cell.get_text(" ", strip=True), flags=re.IGNORECASE).strip()
    if text and len(text) <= 80 and not re.search(r"\d{3,}|^[—–-]$", text):
        return [{"name": text, "wiki_title": ""}]
    return []


def extract_program_candidates(page, *, series_name, season):
    """Return explicit contestant and stage/lineup candidates with row refs."""
    spec = SPECS.get(series_name)
    if spec is None:
        raise ValueError("Missing program-specific mapping")
    soup = BeautifulSoup(page.html, "html.parser")
    cast, performances, rejected = [], [], []
    for table_index, table in enumerate(soup.find_all("table"), 1):
        heading = _heading_for(table)
        if not heading:
            continue
        cast_section = any(token in heading for token in spec.cast_headings)
        match = re.search(spec.stage_pattern, heading, re.IGNORECASE)
        if not cast_section and not match:
            continue
        try:
            rows = list(_table_grid(table))
        except ValueError as exc:
            rejected.append(
                {"table": table_index, "reason": "invalid_table_grid:" + str(exc), "heading": heading}
            )
            continue
        if not rows:
            continue
        if cast_section:
            header = _header(rows, {"name": spec.cast_headers})
            if header:
                header_row, cols = header
                header_labels = [
                    _label(cell.get_text(" ", strip=True))
                    for cell, origin in rows[header_row - 1][1].values()
                    if origin == header_row
                ]
                if spec.cast_context_headers and not any(
                    _column(label, spec.cast_context_headers) for label in header_labels
                ):
                    continue
                name_col = cols["name"]
                for row_index, row in rows:
                    if row_index <= header_row or name_col not in row or row[name_col][1] != row_index:
                        continue
                    for person in _people(row[name_col][0]):
                        cast.append(
                            {
                                **person,
                                "series_name": series_name,
                                "season": season,
                                "source_url": page.source_url,
                                "source_record": f"pageid:{page.pageid}:revid:{page.revid}:table:{table_index}:row:{row_index}",
                                "evidence": f"{person['name']} appears in explicit participant column",
                            }
                        )
            if series_name == "King of Rap" and "thi sinh" in heading:
                # King of Rap's bracket tables spread contestants over many
                # columns, each cell formatted "legal name (stage name) votes".
                # Emit stage-name candidates only; identity resolution must
                # match a locked Artist before an edge can be materialized.
                header_row = rows[0][0]
                candidate_cols = {
                    col
                    for col, (cell, origin) in rows[0][1].items()
                    if origin == header_row and "thi sinh" in _label(cell.get_text(" ", strip=True))
                }
                for row_index, row in rows:
                    if row_index <= header_row:
                        continue
                    for col in candidate_cols:
                        if col not in row or row[col][1] != row_index:
                            continue
                        raw = row[col][0].get_text(" ", strip=True)
                        alias = re.search(r"\(([^()]{2,45})\)", raw)
                        if not alias:
                            continue
                        name = alias.group(1).strip()
                        if not name or re.fullmatch(r"\d+", name):
                            continue
                        cast.append(
                            {
                                "name": name,
                                "wiki_title": "",
                                "series_name": series_name,
                                "season": season,
                                "source_url": page.source_url,
                                "source_record": f"pageid:{page.pageid}:revid:{page.revid}:table:{table_index}:row:{row_index}:col:{col}",
                                "evidence": f"{name} appears in contestant bracket cell",
                            }
                        )
        if not match:
            continue
        stage_number = next((g for g in match.groups() if g), "")
        stage_number = {"first": "1", "second": "2", "third": "3", "fourth": "4", "fifth": "5"}.get(
            stage_number, stage_number
        )
        stage_name = heading
        header = _header(rows, {"song": spec.song_headers, "performer": spec.performer_headers})
        if not header:
            rejected.append(
                {
                    "table": table_index,
                    "reason": "missing_explicit_song_or_performer_columns",
                    "heading": heading,
                }
            )
            continue
        header_row, cols = header
        team_col = next(
            (
                col
                for col, (cell, origin) in rows[header_row - 1][1].items()
                if origin == header_row and _column(_label(cell.get_text(" ", strip=True)), spec.team_headers)
            ),
            None,
        )
        for row_index, row in rows:
            if row_index <= header_row or cols["song"] not in row or cols["performer"] not in row:
                continue
            song_cell, origin = row[cols["song"]]
            if origin != row_index:
                continue
            raw = song_cell.get_text(" ", strip=True)
            quoted = re.search(r'["“]([^"”]{2,110})["”]', raw)
            if not quoted:
                rejected.append(
                    {"table": table_index, "row": row_index, "reason": "song_title_not_explicitly_quoted"}
                )
                continue
            title = quoted.group(1).strip()
            if not title or len(title) > 110 or _label(title) in spec.song_headers:
                continue
            performers = _people(row[cols["performer"]][0])
            if not performers:
                rejected.append({"table": table_index, "row": row_index, "reason": "no_explicit_performer"})
                continue
            team = (
                row[team_col][0].get_text(" ", strip=True) if team_col is not None and team_col in row else ""
            )
            performances.append(
                {
                    "series_name": series_name,
                    "season": season,
                    "stage_name": stage_name,
                    "stage_order": stage_number,
                    "song_title": title,
                    "performers": performers,
                    "team": team if len(team) <= 80 else "",
                    "source_url": page.source_url,
                    "source_record": f"pageid:{page.pageid}:revid:{page.revid}:table:{table_index}:row:{row_index}",
                    "evidence": f"{title} and performer lineup appear in the same stage table row",
                }
            )
    return {
        "cast": cast,
        "performances": performances,
        "rejected": rejected,
        "pageid": page.pageid,
        "revid": page.revid,
        "source_url": page.source_url,
    }


def cached_page(title, lang, directories):
    for directory in directories:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                api_url = data.get("api_url")
                if api_url and api_url != f"https://{lang}.wikipedia.org/w/api.php":
                    continue
                if data.get("params", {}).get("action") == "parse" and data["params"].get("page") == title:
                    page = parse_page(data["response"])
                    if lang == "en":
                        page.source_url = page.source_url.replace("vi.wikipedia.org", "en.wikipedia.org")
                    return page
            except (ValueError, KeyError, APIError):
                continue
    return None


def page_matches_season(page, seed):
    # All five new sources must be season-specific pages. Redirects to a
    # general series article are discovery, not evidence for this season.
    title = accentless_candidate_key(page.title)
    number = re.escape(str(seed["season"]))
    return bool(re.search(r"(?:mua|season)\s*" + number + r"\b", title))
