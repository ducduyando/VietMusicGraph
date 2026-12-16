"""Extract season-scoped appearances from revision-pinned Vietnamese Wikipedia tables."""

import re
from bs4 import BeautifulSoup

from vietmusicgraph.ingestion.adapters.competition_tables import _table_grid


def clean(cell):
    return " ".join(cell.stripped_strings).strip()


def record(cell):
    anchor = cell.select_one('a[href^="/wiki/"][title]')
    return clean(cell), anchor["title"] if anchor else ""


def parse(page):
    soup = BeautifulSoup(page["text"], "html.parser")
    for note in soup.select("sup, .sortkey"):
        note.decompose()
    title = page["title"]
    season = int(re.search(r"mùa (\d+)", title, re.I)[1])
    tables = soup.find_all("table")
    output = []

    def emit(cell, fields, row, coach=None):
        name, article = record(cell)
        if name and name not in {"TBA", "—", "?", "Chưa lộ diện"}:
            output.append(dict(name=name, article=article, fields=fields, row=row, coach=coach))

    if title.startswith("Giọng hát"):
        series = "Giọng hát Việt"
        table = next(t for t in tables if re.search(r"Top \d+ [Tt]hí sinh", clean(t.tr)))
        coach = None
        for i, tr in enumerate(table.find_all("tr")[1:], 2):
            head = tr.find("th", recursive=False)
            if head:
                coach = record(head)
            for cell in tr.find_all("td", recursive=False):
                for br in cell.find_all("br"):
                    br.replace_with(" / ")
                if clean(cell) and coach:
                    emit(cell, ["Đội " + coach[0]], i, coach)
    elif title.startswith("Ca sĩ mặt nạ"):
        series = "Ca sĩ mặt nạ"
        table = next(t for t in tables if "Tên nhân vật Tên nghệ sĩ" in clean(t.tr))
        for i, grid in _table_grid(table, max_columns=64):
            if i <= 3 or 2 not in grid:
                continue
            facts = ["Mascot · " + clean(grid[1][0])]
            for cell, _ in grid.values():
                if clean(cell).casefold() in {"quán quân", "á quân", "hạng ba", "giải ba"}:
                    facts.append(clean(cell))
            emit(grid[2][0], list(dict.fromkeys(facts)), i)
    else:
        series = "Vietnam Idol"
        if season <= 3:
            table = next(t for t in tables if clean(t.tr).startswith("Vòng: Bán kết"))
            start, column = 4, 1
        elif season == 8:
            table = next(t for t in tables if clean(t.tr).startswith("Thí sinh H. Liveshow"))
            start, column = 2, 0
        else:
            table = next(
                t
                for t in tables
                if "Tên thí sinh" in clean(t.tr)
                and "Quê quán" in clean(t.tr)
                and any(word in clean(t.tr) for word in ("Nghề nghiệp", "Ngày tháng năm sinh"))
            )
            start, column = 2, 1
        for i, grid in _table_grid(table, max_columns=64):
            if i < start or column not in grid:
                continue
            facts = []
            if season in (1, 2):
                outcomes = [
                    clean(cell)
                    for col, (cell, origin) in grid.items()
                    if col > 1 and origin == i and clean(cell)
                ]
                facts.extend(
                    "Kết quả · " + value
                    for value in dict.fromkeys(outcomes)
                    if value in {"Chiến thắng", "Á quân", "Về nhì", "Top 10", "Vé vớt"}
                )
                if not facts:
                    facts.append("Có tên trong bảng kết quả bán kết và chung kết")
            if season in (4, 5, 6, 7):
                facts.append("Quê quán theo chương trình · " + clean(grid[3 if season == 4 else 2][0]))
            if season == 8 or season == 3:
                rank = clean(grid[1 if season == 8 else 0][0])
                if rank.isdecimal():
                    facts.append("Hạng " + rank)
            emit(grid[column][0], facts, i)
    # Use named contestant/song columns only. Guest performances belong to another role.
    by_name = {r["name"].casefold(): r for r in output}
    # Blind auditions and televised Idol auditions also include people who never joined a team.
    aliases = {}
    for row in output:
        stage = re.search(r"\(([^()]+)\)$", row["name"])
        if stage:
            aliases.setdefault(stage[1].casefold(), []).append(row)
        for part in row["name"].split(" / "):
            by_name.setdefault(part.casefold(), row)
    for table_index, t in enumerate(tables):
        cols = [clean(c).lower() for c in t.tr.find_all(["td", "th"], recursive=False)] if t.tr else []
        is_blind = series == "Giọng hát Việt" and "lựa chọn" in " ".join(cols)
        heading = t.find_previous(["h3", "h2"])
        round_name = clean(heading) if heading else ""
        is_idol = series == "Vietnam Idol" and round_name.casefold() in {
            "vòng audition",
            "vòng theatre",
            "vòng studio",
            "vòng nhà hát",
            "vòng tuyển chọn",
        }
        if not (is_blind or is_idol):
            continue
        person = next((i for i, c in enumerate(cols) if c.startswith(("thí sinh", "tên thí sinh"))), None)
        song = next((i for i, c in enumerate(cols) if c.startswith(("bài hát", "tiết mục thể hiện"))), None)
        if person is None or song is None:
            continue
        for i, grid in _table_grid(t, max_columns=64):
            if song not in grid or person not in grid or not clean(grid[0][0]).isdigit():
                continue
            cell = grid[person][0]
            if cell.name != "td" or cell is grid[song][0]:
                continue
            for br in cell.find_all("br"):
                br.replace_with(" / ")
            raw = clean(cell)
            name = raw.partition("(")[0].strip() if is_blind else raw
            article = record(cell)[1]
            if is_blind:
                # Some cells link only the hometown in parentheses, not the singer.
                anchor = cell.select_one('a[href^="/wiki/"][title]')
                if not anchor or clean(anchor) != name:
                    article = ""
            if (
                not name
                or name.casefold() == "không"
                or "?" in name
                or "không rõ" in name.casefold()
                or len(name) > 100
            ):
                continue
            row = by_name.get(name.casefold())
            stage = re.search(r"\(([^()]+)\)$", name)
            if not row and stage and len(aliases.get(stage[1].casefold(), [])) == 1:
                row = aliases[stage[1].casefold()][0]
            if row is None:
                row = dict(
                    name=name,
                    article=article,
                    fields=[],
                    row=f"table:{table_index}:row:{i}",
                    coach=None,
                )
                by_name[name.casefold()] = row
                output.append(row)
            evidence = ["Vòng Giấu mặt" if is_blind else round_name]
            origin = next((j for j, c in enumerate(cols) if c == "quê quán"), None)
            if origin is not None and origin in grid:
                evidence.append("Quê quán theo chương trình · " + clean(grid[origin][0]))
            value = clean(grid[song][0])
            if 1 < len(value) <= 150:
                evidence.append("Tiết mục · " + value)
            for detail in evidence:
                if detail not in row["fields"]:
                    row["fields"].append(detail)
    for candidate in tables:
        cols = (
            [clean(c).lower() for c in candidate.tr.find_all(["td", "th"], recursive=False)]
            if candidate.tr
            else []
        )
        person = next(
            (i for i, c in enumerate(cols) if c in {"thí sinh", "tên thí sinh", "tên bí danh"}), None
        )
        song = next((i for i, c in enumerate(cols) if c.startswith(("bài hát", "tiết mục thể hiện"))), None)
        if person is None or song is None:
            continue
        try:
            for i, grid in _table_grid(candidate, max_columns=64):
                if i == 1 or song not in grid or person not in grid:
                    continue
                label = clean(grid[person][0]).casefold()
                r = by_name.get(label)
                if series == "Ca sĩ mặt nạ":
                    r = next(
                        (x for x in output if x["fields"][0][9:].split(" (")[0].casefold() == label), None
                    )
                if r and grid[song][0] is not grid[person][0]:
                    value = clean(grid[song][0])
                    if 1 < len(value) <= 150 and value != "—":
                        fact = "Tiết mục · " + value
                        if fact not in r["fields"]:
                            r["fields"].append(fact)
        except ValueError:
            continue
    return series, season, output
