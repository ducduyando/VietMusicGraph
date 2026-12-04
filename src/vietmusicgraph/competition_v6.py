"""Season-aware, table-only Wikipedia/Wikidata competition facts."""
from dataclasses import dataclass
import re
from bs4 import BeautifulSoup, Tag

from .normalize import accentless_candidate_key

RAP_SERIES_QID = "Q98073778"
SAYHI_SEASON1_QID = "Q126485633"


def claim_values(entity, prop):
    for statement in entity.get("claims", {}).get(prop, []):
        if statement.get("rank") == "deprecated":
            continue
        snak = statement.get("mainsnak", {})
        if snak.get("snaktype") == "value":
            yield statement, snak.get("datavalue", {}).get("value")


def qid_values(entity, prop):
    return [v["id"] for _, v in claim_values(entity, prop) if isinstance(v, dict) and v.get("id")]


def season_number(entity):
    for _, v in claim_values(entity, "P1545"):
        if str(v).isdigit():
            return int(v)
    for statement, _ in claim_values(entity, "P179"):
        for snak in statement.get("qualifiers", {}).get("P1545", []):
            value = snak.get("datavalue", {}).get("value")
            if str(value).isdigit():
                return int(value)
    labels = entity.get("labels", {})
    for language in ("vi", "en"):
        label = labels.get(language, {}).get("value", "")
        m = re.search(r"(?:mùa|season)\s*(\d+)", label, re.I)
        if m:
            return int(m.group(1))
    return None


def year_from_entity(entity):
    for prop in ("P580", "P571"):
        for _, v in claim_values(entity, prop):
            if isinstance(v, dict):
                m = re.match(r"\+?(\d{4})-", v.get("time", ""))
                if m:
                    return int(m.group(1))
    return None


@dataclass
class Season:
    qid: str
    series_name: str
    season: int
    year: int | None
    title: str
    page_title: str | None
    winner_qids: list[str]
    wikidata_revid: int

    @property
    def id(self):
        return "wikidata:competition:" + self.qid


def season_from_entity(entity, series_name):
    number = season_number(entity)
    if number is None or number < 1:
        raise ValueError("Season ordinal missing or invalid")
    title = entity.get("labels", {}).get("vi", {}).get("value") or entity.get("labels", {}).get("en", {}).get("value")
    if not title:
        raise ValueError("Season label missing")
    return Season(entity["id"], series_name, number, year_from_entity(entity), title,
                  entity.get("sitelinks", {}).get("viwiki", {}).get("title"),
                  qid_values(entity, "P1346"), entity["lastrevid"])


def _heading(tag):
    text = tag.get_text(" ", strip=True)
    return accentless_candidate_key(re.sub(r"\[\s*(?:sửa|edit).*?\]", "", text, flags=re.I))


def _table_after(heading):
    scope = heading.parent if isinstance(heading.parent, Tag) and "mw-heading" in heading.parent.get("class", []) else heading
    for sibling in scope.next_siblings:
        if getattr(sibling, "name", None) in {"h2", "h3", "h4"} or (
                isinstance(sibling, Tag) and "mw-heading" in sibling.get("class", [])):
            break
        if getattr(sibling, "name", None) == "table":
            return sibling
        if isinstance(sibling, Tag):
            table = sibling.find("table")
            if table:
                return table
    return None


def _name_cell(cell):
    anchor = cell.find("a", href=re.compile(r"^/wiki/|^https://vi\.wikipedia\.org/wiki/"))
    name = cell.get_text(" ", strip=True)
    name = re.sub(r"\[\d+\]", "", name).strip()
    title = anchor.get("title") if anchor else None
    return name, title


def _table_grid(table):
    """Yield logical columns with rowspan/colspan expanded and source row retained."""
    active = {}
    for row_index, tr in enumerate(table.find_all("tr"), 1):
        row = {column: (cell, origin) for column, (cell, _, origin) in active.items()}
        next_active = {column: (cell, left - 1, origin)
                       for column, (cell, left, origin) in active.items() if left > 1}
        column = 0
        for cell in tr.find_all(["th", "td"], recursive=False):
            while column in row:
                column += 1
            try:
                width = int(cell.get("colspan", 1))
                height = int(cell.get("rowspan", 1))
            except ValueError:
                width = height = 0
            if not 1 <= width <= 10 or not 1 <= height <= 50:
                raise ValueError("Invalid competition table span")
            for offset in range(width):
                if column + offset in row:
                    raise ValueError("Overlapping competition table cells")
                row[column + offset] = (cell, row_index)
                if height > 1:
                    next_active[column + offset] = (cell, height - 1, row_index)
            column += width
        active = next_active
        yield row_index, row


def _fact(page, season, relation, name, title, table, row, evidence, *, coach_name=None, coach_title=None,
          occupation_text=None):
    return {"competition_id": season.id, "series_name": season.series_name,
            "season": season.season, "year": season.year, "relation": relation,
            "artist_name": name, "artist_wikipedia_title": title,
            "coach_name": coach_name, "coach_wikipedia_title": coach_title,
            "occupation_text": occupation_text,
            "source_system": "wikipedia", "source_url": page.source_url,
            "source_record": f"pageid:{page.pageid}:revid:{page.revid}:table:{table}:row:{row}:season:{season.season}",
            "evidence": evidence, "validation_status": "structured_source_candidate"}


def parse_rap_overview(page, seasons, *, review_rows=None):
    """Extract only explicit season columns and finalists table cells."""
    soup = BeautifulSoup(page.html, "html.parser")
    by_number = {s.season: s for s in seasons if s.series_name == "Rap Việt"}
    facts = []
    for h in soup.find_all("h3"):
        heading = _heading(h)
        if heading in {"huan luyen vien", "giam khao"}:
            relation = "COACH_IN" if heading == "huan luyen vien" else "JUDGE_IN"
            table = _table_after(h)
            if not table:
                continue
            for row_index, row in _table_grid(table):
                if not all(i in row for i in range(5)) or row[0][1] != row_index:
                    continue
                name, title = _name_cell(row[0][0])
                if not name or accentless_candidate_key(name) in {"huan luyen vien", "giam khao"}:
                    continue
                for number in range(1, 5):
                    if number not in by_number:
                        continue
                    cell = row[number][0]
                    if cell.get("colspan", "1") != "1":
                        continue
                    mark = cell.get_text(" ", strip=True)
                    if "✔" in mark or "✓" in mark:
                        facts.append(_fact(page, by_number[number], relation, name, title,
                                           heading, row_index, f"{name} marked {mark} for season {number} in {heading} table"))
        elif re.fullmatch(r"mua\s*[1-9][0-9]*", heading):
            parent = h.find_previous("h2")
            if not parent or "thi sinh" not in _heading(parent) or "chung ket" not in _heading(parent):
                continue
            number = int(re.search(r"\d+", heading).group())
            season = by_number.get(number)
            table = _table_after(h)
            if not season or not table:
                continue
            headers = accentless_candidate_key(" ".join(x.get_text(" ", strip=True) for x in table.find_all("th")))
            if "thi sinh" not in headers:
                continue
            for row_index, row in _table_grid(table):
                if 0 not in row or 1 not in row or row[1][1] != row_index:
                    continue
                first = row[0][0].get_text(" ", strip=True)
                if not re.match(r"^\d+(?:\s*[-–]\s*\d+)?$", first):
                    if review_rows is not None and row[0][0].get("colspan", "1") != "1":
                        name, _ = _name_cell(row[0][0])
                        if name:
                            review_rows.append({"name": name, "season": number,
                                                "reason": "merged_artist_cell_needs_review",
                                                "source_url": page.source_url, "row": row_index})
                    continue
                artist_cell = row[1][0]
                if artist_cell.get("colspan", "1") != "1":
                    if review_rows is not None:
                        name, _ = _name_cell(artist_cell)
                        review_rows.append({"name": name, "season": number,
                                            "reason": "merged_artist_cell_needs_review",
                                            "source_url": page.source_url, "row": row_index})
                    continue
                name, title = _name_cell(artist_cell)
                if not name or len(name) > 80:
                    continue
                facts.append(_fact(page, season, "CONTESTANT_IN", name, title,
                                   "finalists", row_index, f"{name} listed as finalist in season {number} contestant table"))
                if 2 in row and row[2][0] is not artist_cell:
                    coach_cell = row[2][0]
                    if coach_cell.get("colspan", "1") != "1":
                        continue
                    coach_name, coach_title = _name_cell(coach_cell)
                    if coach_name and coach_title:
                        facts.append(_fact(page, season, "COACHED_BY", name, title,
                                           "finalists", row_index, f"Same table row explicitly lists {coach_name} as coach of {name}",
                                           coach_name=coach_name, coach_title=coach_title))
    return facts


def parse_sayhi_season(page, season):
    """Read the 'Danh sách anh trai' table, never the guest table."""
    soup = BeautifulSoup(page.html, "html.parser")
    facts = []
    for h in soup.find_all("h2"):
        if "danh sach" not in _heading(h) or "anh trai" not in _heading(h):
            continue
        table = _table_after(h)
        if not table:
            continue
        headers = accentless_candidate_key(" ".join(x.get_text(" ", strip=True) for x in table.find_all("th")))
        if "anh trai" not in headers or "nghe nghiep" not in headers:
            continue
        for row_index, tr in enumerate(table.find_all("tr"), 1):
            cells = tr.find_all("td", recursive=False)
            if len(cells) < 2:
                continue
            name, title = _name_cell(cells[0])
            if not name or len(name) > 80:
                continue
            facts.append(_fact(page, season, "CONTESTANT_IN", name, title,
                               "anh_trai_list", row_index,
                               f"{name} listed in season {season.season} contestant list table",
                               occupation_text=cells[1].get_text(" ", strip=True)))
    return facts


class CompetitionEnrichmentAdapter:
    def __init__(self, wikipedia_wikidata):
        self.wiki = wikipedia_wikidata

    def fetch(self):
        rap_series = self.wiki.get_wikidata_entity(RAP_SERIES_QID)
        rap_qids = qid_values(rap_series, "P527")
        rap_seasons = []
        for qid in rap_qids:
            entity = self.wiki.get_wikidata_entity(qid)
            if RAP_SERIES_QID not in qid_values(entity, "P179"):
                continue
            rap_seasons.append(season_from_entity(entity, "Rap Việt"))
        sayhi_entity = self.wiki.get_wikidata_entity(SAYHI_SEASON1_QID)
        sayhi_series_ids = set(qid_values(sayhi_entity, "P179"))
        sayhi_seasons = [season_from_entity(sayhi_entity, 'Anh Trai Say Hi')]
        seen = {SAYHI_SEASON1_QID}
        next_qids = qid_values(sayhi_entity, "P156")[:1]
        while next_qids and len(sayhi_seasons) < 4:
            qid = next_qids.pop(0)
            if qid in seen:
                break
            seen.add(qid)
            entity = self.wiki.get_wikidata_entity(qid)
            if sayhi_series_ids and not sayhi_series_ids.intersection(qid_values(entity, "P179")):
                break
            try:
                sayhi_seasons.append(season_from_entity(entity, 'Anh Trai Say Hi'))
            except ValueError:
                break
            next_qids.extend(qid_values(entity, "P156")[:1])
        seasons = sorted(rap_seasons, key=lambda s: s.season) + sorted(sayhi_seasons, key=lambda s: s.season)
        facts = []
        if rap_seasons:
            overview = self.wiki.get_wikipedia_page("Rap Việt")
            facts.extend(parse_rap_overview(overview, rap_seasons))
        for sayhi in sayhi_seasons:
            if sayhi.page_title:
                page = self.wiki.get_wikipedia_page(sayhi.page_title)
                facts.extend(parse_sayhi_season(page, sayhi))
        return seasons, facts
