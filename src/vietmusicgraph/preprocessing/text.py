"""Vietnamese article cleaning, leakage screening and offset-preserving chunking."""

from hashlib import sha256
import re
import unicodedata

from bs4 import BeautifulSoup

from .normalize import match_key

WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
VIET = frozenset(
    "và của là trong một được cho với từ có đã khi những này các vào tại sau đến cũng về theo năm người".split()
)
PHRASES = {
    "collaboration": ("hợp tác", "kết hợp", "song ca", "cộng tác"),
    "production": ("sản xuất âm nhạc", "nhà sản xuất", "producer", "phối khí"),
    "songwriting": ("sáng tác", "nhạc sĩ", "chắp bút"),
    "membership": ("thành viên", "nhóm nhạc", "ban nhạc"),
    "competition": ("thí sinh", "huấn luyện viên", "chung kết", "rap việt"),
    "release": ("phát hành", "album", "đĩa đơn", "ca khúc"),
}
MUSIC = ("âm nhạc", "ca sĩ", "rapper", "ca khúc", "bài hát", "album", "nhạc sĩ", "nhóm nhạc", "rap việt")
END = {"tham khảo", "chú thích", "liên kết ngoài", "xem thêm", "ghi chú", "thư mục"}


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.translate(dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\ufffd\u00ad")))
    return "\n\n".join(" ".join(block.split()) for block in re.split(r"\n\s*\n", normalized) if block.strip())


def digest(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def article_text(html: str) -> str:
    return "\n\n".join(text for _, text in article_blocks(html))


def article_blocks(html: str):
    soup = BeautifulSoup(html, "html.parser")
    for element in soup.select(
        "script, style, nav, footer, aside, .infobox, .navbox, .sidebar, .hatnote, "
        ".mw-editsection, .reference, .reflist, .ambox, .noprint, .metadata, .toc, .shortdescription"
    ):
        if element.parent:
            element.decompose()
    used = set()
    skip = False
    for element in soup.find_all(["h2", "h3", "h4", "p", "li", "tr"]):
        if element.find_parent(["p", "li", "tr"]) is not None:
            continue
        value = normalize_text(element.get_text(" ", strip=True))
        if element.name == "h2":
            skip = match_key(value) in END
        if skip or not value or value in used:
            continue
        if element.name in {"li", "tr"} and len(WORD.findall(value)) < 5:
            continue
        if element.name in {"p", "li", "tr"}:
            used.add(value)
        yield element.name, value


def is_vietnamese(text: str) -> bool:
    words = WORD.findall(text.casefold())
    return len(words) >= 55 and sum(word in VIET for word in words) >= max(8, len(words) // 30)


def keyword_counts(text: str) -> dict[str, int]:
    text = match_key(text)
    return {key: sum(text.count(word) for word in values) for key, values in PHRASES.items()}


def shingles(text: str) -> frozenset[int]:
    words = WORD.findall(match_key(text))
    return frozenset(hash(tuple(words[i : i + 5])) for i in range(max(0, len(words) - 4)))


def similarity(left, right) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def chunks(document: dict, size: int, overlap: int):
    if size < 100 or not 0 <= overlap < size // 2:
        raise ValueError("Invalid chunk size or overlap")
    text = document["text"]
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            floor = start + size // 2
            match = list(re.finditer(r"(?:[.!?][”\"’]?\s+|\n\n)", text[floor:end]))
            if not match:
                match = list(re.finditer(r"\s", text[floor:end]))
            if match:
                end = floor + match[-1].end()
        content = text[start:end].rstrip()
        if content:
            yield {
                "chunk_id": digest(f"{document['document_id']}:{start}:{start + len(content)}")[:24],
                "document_id": document["document_id"],
                "start": start,
                "end": start + len(content),
                "text": content,
                "source_url": document["revision_url"],
                "related_entity_ids": document["related_entity_ids"],
            }
        if end >= len(text):
            break
        next_start = end - overlap
        while next_start < end and not text[next_start].isspace():
            next_start += 1
        while next_start < len(text) and text[next_start].isspace():
            next_start += 1
        start = next_start
