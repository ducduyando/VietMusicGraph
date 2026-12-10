"""Conservative directional checks for the official Vietnamese music relations."""

import re

from vietmusicgraph.preprocessing.normalize import match_key

NEGATED = re.compile(r"\b(?:không|chưa|dự định|tin đồn|nếu|có thể|được cho là)\b")
EXCLUSIVE = re.compile(
    r"(?:đã )?(?:viết|sáng tác|chắp bút)(?=[^.!?;]{0,85}\b(?:riêng|độc quyền)\b)"
    r"[^.!?;]{0,85}\b(?:cho|tặng)(?:\s+(?:ca sĩ|nghệ sĩ|giọng ca))?\s*$"
)
PASSIVE_EXCLUSIVE = re.compile(r"(?:vốn )?được (?:nhạc sĩ )?$")
AFTER_WRITER = re.compile(r"\s*(?:sáng tác|viết|chắp bút)(?: để)? (?:dành )?riêng cho(?:\s+ca sĩ)?\s*$")
DUET = re.compile(r"\b(?:song ca|hát đôi|biểu diễn cùng|trình diễn cùng|hát cùng)(?: (?:cùng|với)){0,2}\s*$")
GROUP = re.compile(r"\b(?:cùng thành lập|đồng sáng lập)\s+(?:nhóm nhạc|ban nhạc)\b")
AFFILIATION = re.compile(
    r"(?P<phrase>dưới sự quản lý của|ký hợp đồng quản lý với|chấm dứt hợp đồng quản lý với|"
    r"thanh lý hợp đồng quản lý với|(?:xác nhận )?rời công ty|được quản lý bởi|trực thuộc công ty quản lý|"
    r"đầu quân (?:về |cho )?(?:công ty giải trí|công ty quản lý))"
    r"\s+(?:(?:công ty giải trí|công ty quản lý|công ty)\s+)?"
    r"(?P<name>(?:[A-ZÀ-ỸĐ0-9][\w.&-]*)(?:\s+[A-ZÀ-ỸĐ0-9][\w.&-]*){0,5})"
)
MANAGER_OF = re.compile(
    r"\b[cC]ông ty quản lý của\s+(?P<artist>.+?)\s+là\s+"
    r"(?P<name>[A-ZÀ-ỸĐ0-9][\w.&-]*(?:\s+[A-ZÀ-ỸĐ0-9][\w.&-]*){0,5})(?=\s*[,.)!?;]|\s+(?:đưa ra|đã đưa ra|xác nhận)\b|\s*$)"
)
CLOSE_CLAUSE = re.compile(r"[.!?;]+(?:\s+|$)|\n+")
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
NAMED_WRITER = re.compile(
    r"\b(?:do\s+(?:nhạc sĩ\s+)?|nhạc sĩ\s+)(?P<name>[A-ZÀ-ỸĐ][\w-]*(?:\s+[A-ZÀ-ỸĐ][\w-]*){1,4})"
    r"\s+(?=(?:đã\s+)?(?:viết|sáng tác|chắp bút)[^.!?;]{0,45}\b(?:riêng|độc quyền)\b)"
)


def clauses(text):
    start = 0
    for boundary in CLOSE_CLAUSE.finditer(text):
        stop = boundary.start()
        if text[start:stop].strip():
            yield start, stop, text[start:stop]
        start = boundary.end()
    if text[start:].strip():
        yield start, len(text), text[start:]


def artist_relations(sentence, artists):
    """Require artist spans and explicit predicates in one non-negated clause."""
    if NEGATED.search(match_key(sentence)):
        return
    for left, right in zip(artists, artists[1:]):
        source, target = left["entity_id"], right["entity_id"]
        if source == target:
            continue
        between = match_key(sentence[left["end"] : right["start"]].strip(" ,"))
        after = match_key(sentence[right["end"] :].strip(" ,"))
        if EXCLUSIVE.fullmatch(between):
            yield source, "WROTE_EXCLUSIVELY_FOR", target, {"credit_kind": "explicit_exclusive"}
        elif len(between) <= 105 and DUET.search(between) and not re.search(r"[,;!?]", between):
            yield (
                source,
                "PERFORMED_WITH",
                target,
                {"performance_kind": "duet" if "song ca" in between or "hát đôi" in between else "joint"},
            )
        elif re.fullmatch(r"(?:và|cùng|với)", between) and re.match(
            r"(?:đã )?(?:cùng (?:biểu diễn|trình diễn|song ca)|song ca)\b", after
        ):
            yield source, "PERFORMED_WITH", target, {"performance_kind": "joint"}
        elif re.fullmatch(r"(?:và|cùng|với)", between) and GROUP.search(after[:90]):
            yield source, "CO_FOUNDED_GROUP_WITH", target, {"performance_kind": "cofounding"}
        elif (
            len(between) <= 100
            and GROUP.match(between)
            and re.search(r"\bvới\s+(?:các thành viên (?:khác )?gồm\s+)?$", between)
        ):
            yield source, "CO_FOUNDED_GROUP_WITH", target, {"performance_kind": "cofounding"}
    for first, writer, singer in zip(artists, artists[1:], artists[2:]):
        first_gap = match_key(sentence[first["end"] : writer["start"]])
        second_gap = match_key(sentence[writer["end"] : singer["start"]])
        if (
            first["entity_id"] == singer["entity_id"]
            and writer["entity_id"] != singer["entity_id"]
            and PASSIVE_EXCLUSIVE.search(first_gap)
            and AFTER_WRITER.fullmatch(second_gap)
        ):
            yield (
                writer["entity_id"],
                "WROTE_EXCLUSIVELY_FOR",
                singer["entity_id"],
                {"credit_kind": "explicit_exclusive"},
            )


def management_mentions(sentence, artists):
    for match in MANAGER_OF.finditer(sentence):
        actor = next(
            (artist for artist in artists if (artist["start"], artist["end"]) == match.span("artist")),
            None,
        )
        if actor and not NEGATED.search(match_key(sentence[: match.end()])):
            yield (
                actor["entity_id"],
                match["name"].rstrip(".,"),
                {
                    "event_type": "affiliation",
                    "contract_status": "unknown",
                },
            )
    if NEGATED.search(match_key(sentence)):
        return
    for match in AFFILIATION.finditer(sentence):
        previous = [artist for artist in artists if artist["end"] <= match.start()]
        if not previous:
            continue
        actor = previous[-1]
        gap = match_key(sentence[actor["end"] : match.start()])
        if not re.fullmatch(
            r"(?:đã |chính thức |từng |hiện |tiếp tục |sau đó |,\s*)*", gap + (" " if gap else "")
        ):
            if match["phrase"] != "dưới sự quản lý của" or not re.fullmatch(
                r"(?:chính thức |đã |từng )?(?:chuyển hướng sang ca hát|hoạt động|hoạt động nghệ thuật)"
                r"(?: (?:vào |từ )?(?:đầu |cuối )?năm (?:19|20)\d{2})?",
                gap,
            ):
                continue
        phrase = match["phrase"]
        event = (
            "termination"
            if phrase.startswith(("chấm", "thanh"))
            else "signing"
            if phrase.startswith("ký")
            else "departure"
            if "rời công ty" in phrase
            else "affiliation"
        )
        years = set(YEAR.findall(sentence))
        year = next(iter(years)) if len(years) == 1 else None
        yield (
            actor["entity_id"],
            match["name"].rstrip(".,"),
            {
                "event_type": event,
                "event_year": year,
                "date_precision": "year" if year else None,
                "contract_status": {"termination": "terminated", "departure": "historical"}.get(
                    event, "unknown"
                ),
                "start_date": year if event == "signing" else None,
                "end_date": year if event in {"termination", "departure"} else None,
            },
        )
