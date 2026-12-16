"""Extract bounded, source-specific facts from Vietnamese music infoboxes."""

from html import unescape
import re
from urllib.parse import unquote, urlsplit, quote
from unicodedata import normalize


def key(s):
    return " ".join(normalize("NFC", s).casefold().split())


def base(s):
    return key(s.split(" (")[0])


def clean(s):
    s = re.split(r"<ref|<!--|<small", s, flags=re.I)[0]
    s = re.sub(r"\[\[(?:[^\]|]+\|)?([^\]]+)\]\]", r"\1", s)
    return unescape(s.replace("''", "").strip(' *"“”\t'))


def fields(text):
    result = {}
    for line in text[:6500].splitlines():
        if line.startswith("=="):
            break
        m = re.match(r"^\s*\|\s*([^=|]{1,40})\s*=\s*(.*)", line)
        if m:
            field = key(m[1]).replace("_", " ")
            result.setdefault(field, m[2])
        elif line.startswith("*") and result:
            field = list(result)[-1]
            if field in ["genre", "thể loại", "dòng nhạc"]:
                result[field] += "|" + line
    return result


GENRES = {
    key(s): s
    for s in "V-pop|Ballad|Pop|R&B|Hip hop|Rap|Rock|Pop rock|Jazz|Acoustic|Bolero|Nhạc vàng|Nhạc đỏ|Nhạc trẻ|Nhạc trữ tình|Nhạc tiền chiến|Nhạc cách mạng|Tình khúc 1954–1975|Nhạc thiếu nhi|Nhạc dân tộc|Dân ca|Nhạc cổ điển|Nhạc quê hương|Nhạc nhẹ|Opera|Dân gian đương đại|Nhạc phản chiến|Nhạc thính phòng|Nhạc Phật giáo|Thánh ca|Blues|Dance|EDM|Electronic|Indie|Indie pop|Indie rock|Folk|Country|Soul|Funk|Disco|Alternative rock|Heavy metal|Trap|Cải lương|Chèo|Tân nhạc|Nhạc phim|Nhạc xuân|Nhạc dân gian|Pop ballad|Rock ballad|Dance-pop|K-pop|Nhạc hải ngoại|Nhạc tình|Nhạc chính luận".split(
        "|"
    )
}
GENRES.update(
    {
        "hip-hop": "Hip-Hop/Rap",
        "hip hop": "Hip-Hop/Rap",
        "vpop": "V-pop",
        "r&b": "R&B/Soul",
        "bolero việt nam": "Bolero",
        "tình khúc 1954-1975": "Tình khúc 1954–1975",
        "nhạc bolero": "Bolero",
    }
)
CATEGORIES = {
    "Rapper Việt Nam": "Rap",
    "Ca sĩ nhạc vàng": "Nhạc vàng",
    "Ca sĩ pop Việt Nam": "Pop",
    "Ca sĩ nhạc trẻ Việt Nam": "Nhạc trẻ",
    "Nhạc sĩ nhạc trẻ": "Nhạc trẻ",
    "Ca sĩ nhạc trữ tình Việt Nam": "Nhạc trữ tình",
    "Ca sĩ dân ca Việt Nam": "Dân ca",
    "Nhạc sĩ nhạc vàng": "Nhạc vàng",
    "Ca sĩ opera Việt Nam": "Opera",
    "Nhạc sĩ tiền chiến": "Nhạc tiền chiến",
    "Ca sĩ nhạc đỏ Việt Nam": "Nhạc đỏ",
    "Nhạc sĩ nhạc đỏ": "Nhạc đỏ",
    "Ca sĩ nhạc tiền chiến Việt Nam": "Nhạc tiền chiến",
    "Nhạc sĩ nhạc cách mạng": "Nhạc cách mạng",
    "Nhạc sĩ tình khúc 1954–1975": "Tình khúc 1954–1975",
    "Nhạc sĩ nhạc cổ điển Việt Nam": "Nhạc cổ điển",
}


def genres(info, text):
    out = {}
    for field in ["thể loại", "dòng nhạc", "genre"]:
        value = clean(info.get(field, "")).replace("}}", "")
        for token in re.split(r"<br\s*/?>|[,;|•]", value, flags=re.I):
            s = key(clean(token))
            name = GENRES.get(s) or GENRES.get(s.removeprefix("nhạc "))
            if name:
                out[name] = field + " = " + clean(token)
    for cat in re.findall(r"\[\[Thể loại:([^]|]+)", text):
        if cat in CATEGORIES:
            out.setdefault(CATEGORIES[cat], "Thể loại / " + cat)
    return out


def profile(page):
    rev = page["revisions"][0]
    text = rev["slots"]["main"]["content"]
    info = fields(text)
    facts = []
    for keys, label in [
        (("tên khai sinh", "birth name"), "Tên khai sinh"),
        (("nơi sinh", "birth place"), "Nơi sinh"),
        (("năm hoạt động", "years active"), "Hoạt động"),
    ]:
        raw = next((info[k] for k in keys if info.get(k)), "")
        value = clean(raw.replace("{{spaced en dash}}", " – ").replace("{{ndash}}", "–"))
        if (
            2 < len(value) < 90
            and not re.search(r"[{}<>|\[\]=?]|không rõ", value, re.I)
            and (label != "Hoạt động" or re.search(r"\d{4}", value))
        ):
            facts.append(label + " · " + value)
    source = "https://vi.wikipedia.org/w/index.php?oldid=" + str(rev["revid"])
    props = dict(
        wikipedia_url="https://vi.wikipedia.org/wiki/" + quote(page["title"].replace(" ", "_")),
        source_pageid=str(page["pageid"]),
        source_revid=str(rev["revid"]),
        wiki_revision=source,
        profile_facts=facts,
    )
    image = page.get("thumbnail", {}).get("source", "").split("?")[0]
    uri = urlsplit(image)
    if (
        uri.hostname in ("upload.wikimedia.org", "thumb.wikimedia.org")
        and uri.scheme == "https"
        and "/commons/" in uri.path
        and re.search(r"\.(jpg|jpeg|png|webp)$", image, re.I)
    ):
        filename = unquote(uri.path.split("/")[-2 if "/thumb/" in uri.path else -1])
        if not re.search("logo|flag|icon|signature|symbol|wikimedia|blank|coat_of_arms", filename, re.I):
            props.update(
                wiki_image=image, image_source="https://commons.wikimedia.org/wiki/File:" + quote(filename)
            )
    return props, genres(info, text), text
