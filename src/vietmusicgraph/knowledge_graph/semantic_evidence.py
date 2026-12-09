"""Independent, directional checks for explicit Vietnamese music assertions."""

import re

from vietmusicgraph.preprocessing.normalize import match_key

NEGATION = re.compile(r"\b(không|chưa|phủ nhận|tin đồn|dự kiến|có thể|sẽ|nghi vấn)\b", re.I)

# Each pattern binds subject and object to a specific predicate, including passive credits.
PATTERNS = {
    "PERFORMED": (
        r"{s} (?:đã )?(?:trình bày|thể hiện|biểu diễn|trình diễn|hát) (?:ca khúc |bài hát )?{o}",
        r"{o} (?:được |là ca khúc )?do {s} (?:trình bày|thể hiện|biểu diễn|trình diễn)",
    ),
    "PRODUCED": (
        r"{s} (?:đã )?(?:đảm nhận vai trò |là nhà |phụ trách )?sản xuất (?:âm nhạc cho |âm nhạc của |cho |ca khúc |bài hát )?{o}",
        r"{o} (?:được |là ca khúc )?do {s} (?:đảm nhận phần )?sản xuất",
    ),
    "FEATURED_ON": (
        r"{s} (?:góp giọng|góp mặt) (?:trong|ở|trên) (?:ca khúc |bài hát )?{o}",
        r"{o} (?:có sự góp giọng của|có sự tham gia của|feat\.) {s}",
    ),
    "SONGWRITER_OF": (
        r"{s} (?:đã )?(?:đồng sáng tác|sáng tác|chắp bút cho|viết) (?:ca khúc |bài hát )?{o}",
        r"{o} (?:được |là ca khúc )?do {s} (?:đồng sáng tác|sáng tác|chắp bút|viết)",
        r"{o} là (?:một )?(?:sáng tác|ca khúc) của nhạc sĩ {s}",
    ),
    "RELEASED": (
        r"{s} (?:đã )?(?:chính thức )?(?:phát hành|ra mắt|cho ra mắt) album {o}",
        r"{o} (?:được |là album )?do {s} phát hành",
    ),
    "CONTAINS": (r"{s} (?:bao gồm|gồm|có) (?:ca khúc |bài hát )?{o}", r"{o} (?:nằm trong|thuộc) album {s}"),
    "AFFILIATED_WITH": (
        r"{s} (?:là thành viên của|đã gia nhập|gia nhập|trực thuộc) (?:nhóm |ban nhạc )?{o}",
        r"{o} có thành viên (?:là )?{s}",
    ),
    "CONTESTANT_IN": (
        r"{s} (?:là thí sinh (?:của|tại)|tham gia với tư cách thí sinh (?:của|tại)|dự thi tại) {o}",
        r"{o} có thí sinh (?:là )?{s}",
    ),
    "COACH_IN": (
        r"{s} (?:là|làm) huấn luyện viên (?:của|tại|cho) {o}",
        r"{o} có huấn luyện viên (?:là )?{s}",
    ),
    "JUDGE_IN": (r"{s} (?:là|làm) giám khảo (?:của|tại|cho) {o}", r"{o} có giám khảo (?:là )?{s}"),
    "COACHED_BY": (r"{s} (?:được|do) {o} huấn luyện", r"{o} (?:đã )?huấn luyện (?:thí sinh )?{s}"),
    "STAGE_OF": (r"{s} (?:là (?:một )?vòng thi|là (?:một )?giai đoạn) (?:của|thuộc) {o}",),
    "HAS_GENRE": (r"{s} (?:thuộc thể loại|mang thể loại|theo phong cách) {o}",),
}


def semantic_issue(quote: str, subject: str, predicate: str, obj: str, *, clause: str | None = None):
    """Return a rejection reason unless the text explicitly binds both roles."""
    if NEGATION.search(clause or quote):
        return "negated_or_uncertain_evidence"
    names = [match_key(name).strip('"“”‘’«»') for name in (subject, obj)]
    normalized = re.sub(r'["“”‘’«»]', "", match_key(quote))
    if not all(names):
        return "missing_endpoint_span"
    s, o = (rf"(?<!\w){re.escape(name)}(?!\w)" for name in names)
    if not re.search(s, normalized) or not re.search(o, normalized):
        return "missing_endpoint_span"
    if any(re.search(pattern.format(s=s, o=o), normalized) for pattern in PATTERNS.get(predicate, ())):
        return None
    if predicate == "FEATURED_ON":
        credit_list = re.search(rf"{o}\s*\(\s*(?:ft|feat)\.?\s+([^()]{{1,180}})\)", normalized)
        if credit_list:
            credited = re.split(r"\s*(?:,|&|\bvà\b)\s*", credit_list[1])
            if names[0] in credited:
                return None
    return "unsupported_relation_semantics"


def enclosing_clause(text, start, end):
    left = re.split(r"[.!?;\n]", text[max(0, start - 100) : start])[-1]
    right = re.split(r"[.!?;\n]", text[end : end + 100])[0]
    return left + text[start:end] + right
