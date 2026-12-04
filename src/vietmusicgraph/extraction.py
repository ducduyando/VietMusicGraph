"""Conservative extraction from explicit structured fields, never co-mentions."""
from urllib.parse import unquote, urlparse
from bs4 import BeautifulSoup
from .models import Edge, Graph, Node
from .normalize import match_key, normalize_name

ROLE_HEADERS = {
    "nghệ sĩ": "PERFORMED", "ca sĩ": "PERFORMED", "trình bày": "PERFORMED", "performer": "PERFORMED",
    "featured artist": "FEATURED_ON", "nghệ sĩ góp giọng": "FEATURED_ON", "góp giọng": "FEATURED_ON",
    "nhà sản xuất": "PRODUCED", "sản xuất": "PRODUCED", "producer": "PRODUCED",
    "sáng tác": "SONGWRITER_OF", "nhạc sĩ": "SONGWRITER_OF", "composer": "SONGWRITER_OF",
    "lyricist": "SONGWRITER_OF", "viết lời": "SONGWRITER_OF",
    "thí sinh": "CONTESTANT_IN", "contestant": "CONTESTANT_IN",
    "huấn luyện viên": "COACH_IN", "coach": "COACH_IN",
    "giám khảo": "JUDGE_IN", "judge": "JUDGE_IN",
    "nghệ sĩ biểu diễn": "PERFORMED_AT", "performing artists": "PERFORMED_AT",
}
AFFILIATION_HEADERS = {"nhóm nhạc", "hãng đĩa", "hãng thu âm", "label", "associated acts", "nhóm", "crew"}
MEMBER_HEADERS = {"thành viên", "thành viên hiện tại", "thành viên cũ", "members", "past members"}
SONG_HEADERS = {"bài hát", "ca khúc", "bản thu", "song", "track"}


def _linked_nodes(cell, registry, expected_type):
    result = {}
    for a in cell.find_all("a", href=True):
        url = urlparse(a["href"])
        if url.netloc and url.netloc != "vi.wikipedia.org":
            continue
        if not url.path.startswith("/wiki/"):
            continue
        if "new" in a.get("class", []):
            continue
        title = unquote(url.path[len("/wiki/"):]).split("#")[0]
        node = registry.by_title(title)
        if node and node.node_type == expected_type:
            result[node.id] = node
    return list(result.values())


def _grid(table):
    """Expand rowspans; reject colspans that obscure column meaning."""
    rows, spans = [], {}
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        row, col = [], 0
        def carry():
            nonlocal col
            while col in spans:
                cell, remaining = spans[col]
                row.append(cell)
                if remaining == 1:
                    del spans[col]
                else:
                    spans[col] = (cell, remaining - 1)
                col += 1
        for cell in cells:
            carry()
            try:
                colspan, rowspan = int(cell.get("colspan", 1)), int(cell.get("rowspan", 1))
            except ValueError:
                return []
            if colspan != 1 or rowspan < 1 or rowspan > 100:
                return []
            row.append(cell)
            if rowspan > 1:
                spans[col] = (cell, rowspan - 1)
            col += 1
        carry()
        rows.append(row)
    return rows


def extract_wikipedia(page, registry, graph):
    subject = registry.by_external("wikipedia:vi", str(page.pageid))
    if not subject or registry.by_title(page.title) != subject:
        return {"status": "unverified_page", "edges_added": 0}
    if subject.is_fixture != page.is_fixture:
        raise ValueError("Cannot mix fixture and live identities")
    if subject.node_type == "Song" and not subject.properties.get("recording_identity_confirmed"):
        return {"status": "song_recording_unconfirmed", "edges_added": 0}
    graph.add_node(subject)
    soup = BeautifulSoup(page.html, "html.parser")
    for ref in soup.select("sup.reference, .sortkey, .mw-editsection"):
        ref.decompose()
    before = len(graph.edges)

    def add(actor, target, relation, evidence, locator, context=""):
        graph.add_node(actor)
        graph.add_node(target)
        graph.add_edge(Edge(actor.id, target.id, relation, page.source_url, "wikipedia",
                            evidence, f"wikipedia:vi:{page.pageid}:revision:{page.revid}:{locator}",
                            context, page.is_fixture))

    for t_idx, table in enumerate(soup.find_all("table")):
        if "infobox" in table.get("class", []):
            for r_idx, tr in enumerate(table.find_all("tr")):
                if tr.find_parent("table") is not table:
                    continue
                th, td = tr.find("th", recursive=False), tr.find("td", recursive=False)
                if not th or not td:
                    continue
                header = match_key(th.get_text(" ", strip=True))
                evidence = normalize_name(tr.get_text(" ", strip=True))
                locator = f"infobox:{t_idx}:row:{r_idx}"
                if subject.node_type == "Artist" and header in AFFILIATION_HEADERS - {"associated acts"}:
                    # 'associated acts' can mean collaborators, not formal membership.
                    for collective in _linked_nodes(td, registry, "Collective"):
                        add(subject, collective, "AFFILIATED_WITH", evidence, locator)
                elif subject.node_type == "Collective" and header in MEMBER_HEADERS:
                    for artist in _linked_nodes(td, registry, "Artist"):
                        add(artist, subject, "AFFILIATED_WITH", evidence, locator)
                elif subject.node_type == "Song" and ROLE_HEADERS.get(header) in {"PERFORMED", "FEATURED_ON", "PRODUCED", "SONGWRITER_OF"}:
                    for artist in _linked_nodes(td, registry, "Artist"):
                        add(artist, subject, ROLE_HEADERS[header], evidence, locator)
                elif subject.node_type == "Album" and header in {"nghệ sĩ", "artist"}:
                    for artist in _linked_nodes(td, registry, "Artist"):
                        add(artist, subject, "RELEASED", evidence, locator)
            continue
        rows = _grid(table)
        if not rows or not all(c.name == "th" for c in rows[0]):
            continue
        headers = [match_key(c.get_text(" ", strip=True)) for c in rows[0]]
        if len(headers) != len(set(headers)):
            continue
        for r_idx, row in enumerate(rows[1:], 1):
            if len(row) != len(headers) or all(c.name == "th" for c in row):
                continue
            evidence = " | ".join(f"{h}: {normalize_name(c.get_text(' ', strip=True))}" for h, c in zip(headers, row))
            locator = f"table:{t_idx}:row:{r_idx}"
            roles = {}
            songs = []
            for header, cell in zip(headers, row):
                if header in SONG_HEADERS:
                    songs.extend(n for n in _linked_nodes(cell, registry, "Song") if n.properties.get("recording_identity_confirmed"))
                relation = ROLE_HEADERS.get(header)
                if relation:
                    roles.setdefault(relation, []).extend(_linked_nodes(cell, registry, "Artist"))
            if subject.node_type == "Competition":
                for relation in ["CONTESTANT_IN", "COACH_IN", "JUDGE_IN"]:
                    for artist in roles.get(relation, []):
                        add(artist, subject, relation, evidence, locator)
                contestants = {n.id: n for n in roles.get("CONTESTANT_IN", [])}
                coaches = {n.id: n for n in roles.get("COACH_IN", [])}
                # Only an unambiguous explicit team assignment in the same row.
                if len(contestants) == len(coaches) == 1:
                    add(next(iter(contestants.values())), next(iter(coaches.values())), "COACHED_BY", evidence, locator, subject.id)
            elif subject.node_type == "Event":
                for artist in roles.get("PERFORMED_AT", []):
                    add(artist, subject, "PERFORMED_AT", evidence, locator)
            if len({s.id for s in songs}) != 1:
                continue  # Multiple songs and multiple credits in one cell are ambiguous.
            song = songs[0]
            if subject.node_type == "Album":
                add(subject, song, "CONTAINS", evidence, locator)
            for relation in ["PERFORMED", "FEATURED_ON", "PRODUCED", "SONGWRITER_OF"]:
                for artist in roles.get(relation, []):
                    add(artist, song, relation, evidence, locator)
    return {"status": "parsed", "edges_added": len(graph.edges) - before}


def extract_spotify_fixture(bundle, registry, graph):
    """Only schema fixtures, not downloaded Spotify Content, enter this adapter.

    Performer confirmations are a separate human-reviewed sidecar, never an API
    field. Multi-artist list membership and list position do not determine roles.
    """
    from .policy import require_spotify_graph_permission
    from .spotify import spotify_id
    if bundle.get("is_fixture") is not True:
        require_spotify_graph_permission()
    for album in bundle["albums"]:
        album_id = spotify_id(album["id"])
        album_url = f"https://open.spotify.com/album/{album_id}"
        album_node = Node(f"fixture:spotify:album:{album_id}", "Album", album["name"], "spotify", album_url, album_id, True,
                          {"release_date": album.get("release_date"), "release_date_precision": album.get("release_date_precision")})
        graph.add_node(album_node)
        for credit in album.get("artists", []):
            artist = registry.by_external("spotify", credit["id"])
            if not artist or not artist.is_fixture:
                continue
            graph.add_node(artist)
            graph.add_edge(Edge(artist.id, album_node.id, "RELEASED", album_url, "spotify",
                                f"Explicit album artist credit: {credit['id']}", f"fixture:album:{album_id}:artists", is_fixture=True))
        for track in bundle["tracks_by_album"].get(album_id, []):
            tid = spotify_id(track["id"])
            song = Node(f"fixture:spotify:track:{tid}", "Song", track["name"], "spotify",
                        f"https://open.spotify.com/track/{tid}", tid, True,
                        {"artist_credit_ids": [c["id"] for c in track.get("artists", [])],
                         "duration_ms": track.get("duration_ms"), "song_semantics": "spotify_track_recording",
                         "recording_identity_confirmed": True})
            graph.add_node(song)
            graph.add_edge(Edge(album_node.id, song.id, "CONTAINS", album_url, "spotify",
                                f"Album tracklist contains track {tid}", f"fixture:album:{album_id}:track:{tid}", is_fixture=True))
            credited = {c["id"] for c in track.get("artists", [])}
            for confirmation in bundle.get("performer_confirmations", {}).get(tid, []):
                aid = confirmation["artist_id"]
                artist = registry.by_external("spotify", aid)
                if aid not in credited or not artist or not artist.is_fixture:
                    continue
                if not all(confirmation.get(k) for k in ["reviewed_by", "evidence", "source_url"]):
                    continue
                graph.add_node(artist)
                graph.add_edge(Edge(artist.id, song.id, "PERFORMED", confirmation["source_url"], "wikipedia",
                                    confirmation["evidence"], f"fixture:performer_confirmation:{tid}:{aid}", is_fixture=True))
