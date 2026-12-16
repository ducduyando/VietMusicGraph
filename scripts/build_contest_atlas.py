"""Build a private competition snapshot from cached, revision-pinned source data."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256 as digest
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote

from competition_rosters import parse
from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.knowledge_graph.schema import relationship_id, relationship_key
from vietmusicgraph.knowledge_graph.snapshot import export_run, verify_run, summarize
from vietmusicgraph.preprocessing.atlas_wiki import profile, key


def build(parent, sources, out):
    verify_run(parent)
    if out.exists():
        raise FileExistsError(out)
    graph = json.loads((parent / "preview.json").read_bytes())
    graph.update(baseline_run_id=graph["run_id"], run_id=out.name)
    for row in graph["nodes"] + graph["edges"]:
        row["run_id"] = out.name
    nodes = {n["id"]: n for n in graph["nodes"]}
    edges = {relationship_key(e): e for e in graph["edges"]}
    old_counts = len(nodes), len(edges)
    # Rap Việt season 2, "Còn thở là còn gỡ" (released as "CÒN THỞ CÒN GỠ").
    wuyn = nodes.get("itunes:artist:1288650690")
    scoped = "wikipedia:scoped-artist:e12efa938316e1757f66245a"
    if (
        wuyn
        and scoped in nodes
        and any(
            r.get("artistId") == 1288650690
            and key(r.get("trackName", "")) == "còn thở còn gỡ"
            and key(r["collectionName"]).startswith("rap việt")
            for f in sources.glob("show-tracks-*.json")
            for r in json.loads(f.read_bytes())
        )
    ):
        wuyn["aliases"] = list(dict.fromkeys([*(wuyn.get("aliases") or []), nodes.pop(scoped)["name"]]))
        for row in edges.values():
            for endpoint in ("source", "target"):
                if row[endpoint] == scoped:
                    row[endpoint] = wuyn["id"]
                    row["edge_id"] = relationship_id(row)
        edges = {relationship_key(e): e for e in edges.values()}
    pages, redirects, by_pid, by_title = {}, {}, {}, {}
    for f in sorted(sources.glob("bio-*.json")):
        batch = json.loads(f.read_bytes())
        for mapping in batch.get("redirects", []) + batch.get("normalized", []):
            redirects[key(mapping["from"])] = key(mapping["to"])
        for p in batch["pages"]:
            if p.get("revisions"):
                pages[key(p["title"])] = p
    for n in nodes.values():
        if n["type"] != "Artist":
            continue
        if n.get("source_pageid"):
            by_pid[str(n["source_pageid"])] = n
        if n.get("wikipedia_url"):
            by_title[key(unquote(n["wikipedia_url"].split("/")[-1]).replace("_", " "))] = n
    review, seasons = [], {}

    def node(identifier, kind, name, url, **attrs):
        if identifier not in nodes:
            nodes[identifier] = dict(
                id=identifier, type=kind, name=name, run_id=out.name, source_urls=[url], **attrs
            )
        return nodes[identifier]

    memberships = {(e["source"], e["target"]) for e in edges.values() if e["relation"] == "CONTESTANT_IN"}

    def edge(a, relation, b, url, record, proof, **attrs):
        if relation == "CONTESTANT_IN":
            pair = (a["id"], b["id"])
            if pair in memberships:
                return
            memberships.add(pair)
        wiki = ".wikipedia.org/" in url
        row = dict(
            source=a["id"],
            relation=relation,
            target=b["id"],
            source_url=url,
            source_record=record,
            evidence=proof,
            attribution_method="wikipedia_structured_table" if wiki else "itunes_explicit_credit",
            storage_rights="CC-BY-SA_attribution_required" if wiki else "pending",
            validation_status="source_supported_candidate",
            run_id=out.name,
            **attrs,
        )
        edges.setdefault(relationship_key(row), row)

    def identify(name, article, series, season_node, url, existing=None):
        title = key(article or name)
        for _ in range(4):
            title = redirects.get(title, title)
        page = pages.get(title)
        if page:
            text = page["revisions"][0]["slots"]["main"]["content"]
            corroborated = article or (
                any(
                    v in key(text)
                    for v in [key(series), "thần tượng âm nhạc" if series == "Vietnam Idol" else key(series)]
                )
                and re.search(r"ca sĩ|rapper|nhạc sĩ|nghệ sĩ", text[:6500], re.I)
                and not re.search(r"định hướng|disambiguation", text[:500], re.I)
            )
            if corroborated:
                pid = str(page["pageid"])
                artist = by_pid.get(pid) or by_title.get(title) or existing
                if existing and artist and existing["id"] != artist["id"]:
                    review.append([name, "existing identity differs", artist["id"], existing["id"]])
                    return existing
                artist = artist or node(
                    "wiki:artist:" + pid,
                    "Artist",
                    page["title"].split(" (")[0],
                    url,
                    primary_role="performer",
                )
                props, _, _ = profile(page)
                for k, v in props.items():
                    if v and not artist.get(k):
                        artist[k] = v
                by_pid[pid] = artist
                by_title[title] = artist
                return artist
        if article and key(article) in by_title:
            return by_title[key(article)]
        if existing:
            return existing
        identifier = digest((season_node["id"] + "|" + key(name)).encode()).hexdigest()[:20]
        review.append([name, "season-scoped identity", season_node["name"]])
        return node("contest:artist:" + identifier, "Artist", name, url, primary_role="performer")

    old_members = [e for e in edges.values() if e["relation"] == "CONTESTANT_IN"]
    for e in old_members:
        artist, season_node = nodes[e["source"]], nodes[e["target"]]
        identify(
            artist["name"],
            "",
            season_node.get("series_name") or season_node["name"],
            season_node,
            e["source_url"],
            artist,
        )

    for f in sorted(sources.glob("*(*.json")):
        page = json.loads(f.read_bytes())
        series, season, items = parse(page)
        label = f"{series} mùa {season}"
        url = "https://vi.wikipedia.org/w/index.php?oldid=" + str(page["revid"])
        show = node(
            "vi:competition:" + str(page["pageid"]),
            "Competition",
            label,
            url,
            series_name=series,
            season=season,
        )
        people = set()
        for item in items:
            rec = f"pageid:{page['pageid']}:revid:{page['revid']}:season:{season}:row:{item['row']}"
            performers = re.split(r" / | & |, | - ", item["name"])
            for name in performers:
                artist = identify(name, item["article"] if len(performers) == 1 else "", series, show, url)
                people.add(artist["id"])
                fields = item["fields"]
                proof = " · ".join([name, label, *fields])
                edge(artist, "CONTESTANT_IN", show, url, rec, proof, competition_id=show["id"], season=season)
                details = artist.setdefault("contest_details", [])
                entry = dict(season=label, url=url, details=fields)
                if entry not in details:
                    details.append(entry)
                if item["coach"]:
                    coach = identify(*item["coach"], series, show, url)
                    edge(coach, "COACH_IN", show, url, rec, proof, competition_id=show["id"])
                    if coach != artist:
                        edge(artist, "COACHED_BY", coach, url, rec, proof, competition_id=show["id"])
                for fact in fields:
                    if fact.startswith("Tiết mục · "):
                        title = fact.removeprefix("Tiết mục · ")
                        sid = digest((show["id"] + item["name"] + title).encode()).hexdigest()[:20]
                        song = node(
                            "contest:performance:" + sid,
                            "Song",
                            title,
                            url,
                            version="competition_performance",
                        )
                        edge(artist, "PERFORMED", song, url, rec, proof, competition_id=show["id"])
        seasons[label] = len(people)

    # Season and stage name together identify a previously recorded contestant.
    from bs4 import BeautifulSoup

    rap_members = {(e["target"], key(nodes[e["source"]]["name"])): nodes[e["source"]] for e in old_members}
    # Reviewed differences between audition and team tables, scoped to one season.
    variants = [
        (1, "Lil Cell", "Lil.Cell"),
        (1, "Tony D.", "Tony D"),
        (2, "Lil Wuyn", "Lil' Wuyn"),
        (2, "Lil'Wuyn", "Lil' Wuyn"),
        (3, "Snoopdee", "Snoop Dee"),
        (3, "Minh Lai", "MinhLai"),
        (3, "Richie D.Icy", "Richie D. Icy"),
    ]
    for (sid, canonical), person in list(rap_members.items()):
        for season, original, alt in variants:
            if nodes[sid]["name"] == f"Rap Việt mùa {season}" and canonical == key(original):
                rap_members[sid, key(alt)] = person
                person["aliases"] = list(dict.fromkeys([*(person.get("aliases") or []), alt]))
    for f in sorted(sources.glob("rap-*.json")):
        page = json.loads(f.read_bytes())
        match = re.search(r"mùa (\d+)", page["title"])
        if not match:
            continue
        label = "Rap Việt mùa " + match[1]
        show = next(n for n in nodes.values() if n["type"] == "Competition" and n["name"] == label)
        url = "https://vi.wikipedia.org/w/index.php?oldid=" + str(page["revid"])
        soup = BeautifulSoup(page["text"], "html.parser")
        for note in soup.select("sup"):
            note.decompose()
        table = next(
            t
            for t in soup.find_all("table")
            if "rap name" in t.tr.get_text(" ", strip=True).casefold()
            and "Bài hát dự thi" in t.tr.get_text(" ", strip=True)
        )
        for idx, tr in enumerate(table.select("tr"), 1):
            cells = tr.find_all(["td", "th"], recursive=False)
            if len(cells) < 4 or cells[0].name != "td":
                continue
            text = cells[0].get_text(" ", strip=True)
            songtext = cells[1].get_text(" ", strip=True)
            name = re.search(r"\(([^()]+)\)", text)
            real = text.partition("(")[0].strip()
            if not real or len(real) > 60 or "," in text or not songtext.startswith('"'):
                continue
            name = name[1].strip() if name else real
            songtitle = songtext.split('"')[1].strip()
            if not songtitle:
                continue
            rec = f"pageid:{page['pageid']}:revid:{page['revid']}:auditions:row:{idx}"
            artist = rap_members.get((show["id"], key(name)))
            if artist is None:
                article = cells[0].select_one('a[href^="/wiki/"][title]')
                artist = identify(name, article["title"] if article else "", "Rap Việt", show, url)
            proof = f"{text} · {label} · {songtext}"
            edge(
                artist,
                "CONTESTANT_IN",
                show,
                url,
                rec,
                proof,
                competition_id=show["id"],
                season=int(match[1]),
            )
            sid = digest((show["id"] + artist["id"] + songtitle).encode()).hexdigest()[:20]
            song = node(
                "contest:performance:" + sid, "Song", songtitle, url, version="competition_performance"
            )
            edge(artist, "PERFORMED", song, url, rec, proof, competition_id=show["id"])
            artist.setdefault("contest_details", []).append(
                dict(
                    season=label, url=url, details=["Tên trong bảng thi · " + real, "Tiết mục · " + songtitle]
                )
            )
    from vietmusicgraph.ingestion.adapters.competition_tables import _table_grid

    # Finals results have an explicit contestant and result column for each season.
    overall = next(
        (
            json.loads(p.read_bytes())
            for p in sources.glob("rap-*.json")
            if json.loads(p.read_bytes())["title"] == "Rap Việt"
        ),
        None,
    )
    if overall:
        soup = BeautifulSoup(overall["text"], "html.parser")
        for note in soup.select("sup"):
            note.decompose()
        finals = [
            t
            for t in soup.find_all("table")
            if t.tr.get_text(" ", strip=True) == "Thứ hạng Thí sinh Huấn luyện viên Kết quả"
        ]
        for season, table in enumerate(finals, 1):
            label = f"Rap Việt mùa {season}"
            show = next(n for n in nodes.values() if n["type"] == "Competition" and n["name"] == label)
            for i, grid in _table_grid(table):
                if i == 1 or 3 not in grid:
                    continue
                artist = rap_members.get((show["id"], key(grid[1][0].get_text(" ", strip=True))))
                if not artist:
                    continue
                outcome = grid[3][0].get_text(" ", strip=True)
                url = "https://vi.wikipedia.org/w/index.php?oldid=" + str(overall["revid"])
                artist.setdefault("contest_details", []).append(
                    dict(
                        season=label,
                        url=url,
                        details=["Kết quả · " + outcome, "HLV · " + grid[2][0].get_text(" ", strip=True)],
                    )
                )
    # The season-four audition and the published recording both identify "Ba ơi".
    robber = (
        rap_members.get((by_rap_four["id"], "robber"))
        if (
            by_rap_four := next(
                (x for x in nodes.values() if x["type"] == "Competition" and x["name"] == "Rap Việt mùa 4"),
                None,
            )
        )
        else None
    )
    confirmed_robber = (
        robber
        and any("Tiết mục · Ba ơi" in row["details"] for row in robber.get("contest_details", []))
        and any(
            r.get("artistId") == 1566994435
            and key(r.get("trackName", "")) == "ba ơi"
            and key(r.get("collectionName", "")).startswith("rap việt 2024")
            for f in sources.glob("show-tracks-*.json")
            for r in json.loads(f.read_bytes())
        )
    )
    if confirmed_robber:
        robber["aliases"] = list(dict.fromkeys([*(robber.get("aliases") or []), "Hustlang Robber"]))
    original_members = {
        (e["target"], key(nodes[e["source"]]["name"])): nodes[e["source"]] for e in old_members
    }
    for f in sorted(sources.glob("prior-*.json")):
        page = json.loads(f.read_bytes())
        show = next(
            n
            for n in nodes.values()
            if n["type"] == "Competition" and n["name"] == f"{page['series']} mùa {page['season']}"
        )
        url = f"https://{page['lang']}.wikipedia.org/w/index.php?oldid={page['revid']}"
        soup = BeautifulSoup(page["text"], "html.parser")
        for note in soup.select("sup"):
            note.decompose()
        king = page["series"] == "King of Rap"

        def is_roster(table):
            header = table.tr.get_text(" ", strip=True).lower()
            return (
                header.startswith("thứ tự thí sinh (rap name)")
                if king
                else header.startswith(
                    (
                        "anh trai nghề nghiệp",
                        "anh tài nghề nghiệp",
                        "em xinh nghề nghiệp",
                        "talented brother occupation",
                    )
                )
            )

        table = next(t for t in soup.find_all("table") if is_roster(t))
        for i, grid in _table_grid(table, max_columns=64):
            if i < 2 or 3 not in grid:
                continue
            cell = grid[1 if king else 0][0]
            if cell.name not in ("td", "th") or (king and not grid[0][0].get_text(strip=True).isdigit()):
                continue
            name = re.sub(r"\s*\[\s*(?:vi|tl)\s*\]", "", cell.get_text(" ", strip=True)).strip()
            facts = []
            if king:
                real = name.partition("(")[0].strip()
                stage = re.search(r"\(([^)]+)\)", name)
                if stage:
                    name = stage[1]
                    facts.append("Tên trong bảng thi · " + real)
            else:
                labels = ["Nghề nghiệp", "Năm sinh"]
                for j, field in enumerate(labels, 1):
                    val = grid[j][0].get_text(" ", strip=True)
                    if val:
                        facts.append(field + " · " + val)
                result = grid[max(grid)][0].get_text(" ", strip=True)
                if result:
                    facts.append("Kết quả · " + result)
            if not name or key(name) in ("anh trai", "em xinh", "anh tài"):
                continue
            anchor = cell.select_one('a[href^="/wiki/"][title]')
            existing = original_members.get((show["id"], key(name)))
            if confirmed_robber and key(name) == "hustlang robber" and page["series"] == "Anh Trai Say Hi":
                existing = robber
            artist = existing or identify(
                name, anchor["title"] if anchor and page["lang"] == "vi" else "", page["series"], show, url
            )
            rec = f"pageid:{page['pageid']}:revid:{page['revid']}:roster:row:{i}"
            edge(
                artist,
                "CONTESTANT_IN",
                show,
                url,
                rec,
                " · ".join([name, show["name"], *facts]),
                competition_id=show["id"],
                season=page["season"],
            )
            artist.setdefault("contest_details", []).append(dict(season=show["name"], url=url, details=facts))
    members = {e["source"] for e in edges.values() if e["relation"] == "CONTESTANT_IN"}
    artists = {
        str(nodes[i]["itunes_artist_id"]): nodes[i] for i in members if nodes[i].get("itunes_artist_id")
    }
    external = {
        field: {str(n[field]): n for n in nodes.values() if n.get(field)}
        for field in ["itunes_track_id", "itunes_collection_id"]
    }

    def product(r, album):
        field, source_field, kind, title, link = (
            ("itunes_collection_id", "collectionId", "Album", "collectionName", "collectionViewUrl")
            if album
            else ("itunes_track_id", "trackId", "Song", "trackName", "trackViewUrl")
        )
        ident = str(r[source_field])
        if ident not in external[field]:
            external[field][ident] = node(
                "itunes:" + kind.lower() + ":" + ident,
                kind,
                r[title],
                r[link],
                **{field: ident},
                release_date=r.get("releaseDate", ""),
            )
        return external[field][ident]

    # Bind chart credits to the matching season roster. Generic release titles cannot resolve identities.
    rosters = defaultdict(lambda: defaultdict(set))
    for e in edges.values():
        if e["relation"] == "CONTESTANT_IN":
            rosters[e["target"]][key(nodes[e["source"]]["name"])].add(e["source"])
    for (sid, spelling), person in rap_members.items():
        rosters[sid][spelling].add(person["id"])
    if confirmed_robber:
        rosters[by_rap_four["id"]]["hustlang robber"].add(robber["id"])
    by_label = {key(n["name"]): n for n in nodes.values() if n["type"] == "Competition"}

    def release_season(title):
        s = key(title.replace('"', "").replace("’", "").replace("–", "-"))
        if s == "rap việt, vòng 1":
            return by_label.get("rap việt mùa 1")
        if s.startswith("rap việt"):
            match = re.search(r"(?:mùa|season)\s*([1-4])", s)
            year = re.search(r"202[0134]", s)
            number = (
                match[1]
                if match
                else ({"2020": "1", "2021": "2", "2023": "3", "2024": "4"}[year[0]] if year else None)
            )
            if not number and re.match(r"rap việt tập \d", s):
                number = "1"
            return by_label.get("rap việt mùa " + (number or ""))
        for series in ("king of rap", "em xinh say hi", "anh trai say hi", "anh trai vượt ngàn chông gai"):
            if not s.startswith(series):
                continue
            number = None
            if series in ("king of rap", "em xinh say hi"):
                number = "1"
            elif "2024" in s or "mùa 1" in s or "season 1" in s:
                number = "1"
            elif re.search("2025|2026|mùa 2|season 2", s):
                number = "2"
            if number:
                return by_label.get(series + " mùa " + number)
        return None

    show_tracks = {}
    for f in sorted(sources.glob("show-tracks-*.json")):
        for r in json.loads(f.read_bytes()):
            if r.get("kind") == "song" and r.get("trackViewUrl"):
                show_tracks[r["trackId"]] = r
    owned = {str(n["itunes_artist_id"]): n["id"] for n in nodes.values() if n.get("itunes_artist_id")}
    candidate_ids = defaultdict(set)
    for r in show_tracks.values():
        show = release_season(r["collectionName"])
        if not show:
            continue
        credits = re.split(r",\s+|\s+&\s+", r["artistName"])
        if show["name"] == "Rap Việt mùa 1":
            credits = ["Dế Choắt" if key(c) == "dế choắt (dc)" else c for c in credits]
        if len(credits) == 1:
            matches = rosters[show["id"]].get(key(credits[0]), set())
            if len(matches) == 1:
                candidate_ids[next(iter(matches))].add(str(r["artistId"]))
        for credit in credits:
            matches = rosters[show["id"]].get(key(credit), set())
            if len(matches) != 1:
                continue
            artist = nodes[next(iter(matches))]
            song = product(r, False)
            rec = "trackId=" + str(r["trackId"])
            proof = r["collectionName"] + " · " + r["artistName"] + " · " + r["trackName"]
            edge(artist, "PERFORMED", song, r["trackViewUrl"], rec, proof)
            if r.get("collectionViewUrl"):
                album = product(r, True)
                edge(album, "CONTAINS", song, r["trackViewUrl"], rec, proof)
                edge(
                    album,
                    "STAGE_OF",
                    show,
                    r["collectionViewUrl"],
                    "collectionId=" + str(r["collectionId"]),
                    proof,
                )
    for ident, candidates in candidate_ids.items():
        if len(candidates) != 1 or nodes[ident].get("itunes_artist_id"):
            continue
        aid = next(iter(candidates))
        if aid in owned:
            continue
        nodes[ident]["itunes_artist_id"] = aid
        nodes[ident]["itunes_identity_method"] = (
            "single credited artist on release matching competition and season roster"
        )
        artists[aid] = nodes[ident]
        owned[aid] = ident

    collections = {}
    files = (
        sorted(sources.glob("apple-*.json"))
        + sorted(sources.glob("tracks-*.json"))
        + sorted(sources.glob("artist-songs-*.json"))
    )
    records = [r for f in files for r in json.loads(f.read_bytes())]
    for r in records:
        artist = artists.get(str(r.get("artistId")))
        if not artist or r.get("wrapperType") != "collection" or not r.get("collectionViewUrl"):
            continue
        if r.get("trackCount", 0) < 2 or r["collectionName"].endswith(" - Single"):
            continue
        album = product(r, True)
        album.setdefault("album_type", "ep" if r["collectionName"].endswith(" - EP") else "catalog_release")
        album["declared_track_count"] = r["trackCount"]
        collections[r["collectionId"]] = album
        edge(
            artist,
            "RELEASED",
            album,
            r["collectionViewUrl"],
            "collectionId=" + str(r["collectionId"]),
            r["artistName"] + " · " + r["collectionName"],
        )
    # Only use exact, previously bound artist IDs for individual catalog credits.
    records.extend(r for r in show_tracks.values() if str(r.get("artistId")) in artists)
    for r in records:
        album = collections.get(r.get("collectionId"))
        if (
            (not album and str(r.get("artistId")) not in artists)
            or r.get("kind") != "song"
            or not r.get("trackViewUrl")
        ):
            continue
        song = product(r, False)
        rec = "trackId=" + str(r["trackId"])
        if album:
            edge(
                album, "CONTAINS", song, r["trackViewUrl"], rec, r["collectionName"] + " · " + r["trackName"]
            )
        artist = artists.get(str(r.get("artistId")))
        if artist:
            edge(artist, "PERFORMED", song, r["trackViewUrl"], rec, r["artistName"] + " · " + r["trackName"])
    songs = defaultdict(set)
    relations = defaultdict(Counter)
    for e in edges.values():
        relations[e["source"]][e["relation"]] += 1
        if e["relation"] == "CONTAINS":
            songs[e["source"]].add(e["target"])
    for album in collections.values():
        count = len(songs[album["id"]])
        album.update(
            tracklist_returned_count=count, tracklist_complete=count == album["declared_track_count"]
        )
    graph.update(nodes=list(nodes.values()), edges=list(edges.values()))
    stats = summarize(graph)
    if stats["duplicate_external_id_occurrences"] or stats["isolated_nodes"]:
        raise ValueError(stats)
    seasons = {
        n["name"]: len({a for group in rosters[n["id"]].values() for a in group})
        for n in nodes.values()
        if n["type"] == "Competition"
    }
    audit = dict(
        seasons=seasons,
        added_nodes=len(nodes) - old_counts[0],
        added_edges=len(edges) - old_counts[1],
        contestants=len(members),
        with_apple_id=len(artists),
        with_releases=sum(bool(relations[i]["RELEASED"]) for i in members),
        with_songs=sum(bool(relations[i]["PERFORMED"] + relations[i]["FEATURED_ON"]) for i in members),
        participants=[
            dict(id=i, name=nodes[i]["name"], relations=relations[i], wiki=nodes[i].get("wiki_revision"))
            for i in sorted(members)
        ],
        review=review,
    )
    staging = out.with_suffix(".building")
    staging.mkdir(parents=True, exist_ok=True)
    atomic_json(staging / "discovery_audit.json", audit)
    export_run(
        staging,
        graph,
        configuration=dict(
            parent_hash=sha256(parent / "manifest.json"),
            workflow_hash=sha256(Path(__file__)),
            parser_hash=sha256(Path(__file__).with_name("competition_rosters.py")),
            inputs={p.name: sha256(p) for p in sources.glob("*.json")},
        ),
        sources=[parent.name, "vi.wikipedia.org", "itunes.apple.com"],
        code_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        rights="private_mixed_pending",
        lifecycle="private_preview",
    )
    verify_run(staging)
    staging.rename(out)
    print({k: v for k, v in audit.items() if k not in ("participants", "review")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for keyname in ("parent", "sources", "output"):
        parser.add_argument(keyname, type=Path)
    args = parser.parse_args()
    build(args.parent, args.sources, args.output)
