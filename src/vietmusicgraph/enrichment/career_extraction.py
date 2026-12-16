"""Type-specific hybrid NER, context-aware entity linking and rule-based focus relations.

The extractor combines four sources of entity candidates in a fixed priority order:
gazetteer names learned from the development reference and fixed broadcaster, platform and
genre lists; quoted titles typed by their left context; catalogue dictionary spans gated by
type; and cue-anchored name patterns. SLM mentions are used only for Artist, the one type
where the earlier experiments showed they help. Relation rules require an explicit Vietnamese
trigger, schema-valid endpoint types and a clause-local or list-local configuration.
"""

from collections import Counter, defaultdict
from itertools import combinations
import json
import re

from vietmusicgraph.preprocessing.normalize import match_key

FOCUS = ("WROTE_EXCLUSIVELY_FOR", "PERFORMED_WITH", "MANAGED_BY", "COACHED_BY")
SYMMETRIC = {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"}
UPPER = "A-ZÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬĐÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴ"
WORD = rf"[{UPPER}0-9][\w'’.&-]*"
NAME = rf"{WORD}(?:\s+{WORD}){{0,4}}"

BROADCASTERS = re.compile(
    r"(?<!\w)(?:VTV\d{0,2}|HTV\d{0,2}|THVL\d?|SCTV\d{0,2}|VTVCab\s?\d+|VTC\d{0,2}|ANTV|QPVN|VOV\d?|"
    r"BRT|ĐN1-RTV|Yeah1TV|Yan\s?TV|Yantv|Vie Channel|iHay TV|MTV(?: Việt Nam)?|Eleven TV|VieON|FPT Play)(?!\w)"
)
PLATFORMS = (
    "YouTube",
    "Youtube",
    "Spotify",
    "Apple Music",
    "iTunes",
    "SoundCloud",
    "Zing MP3",
    "TikTok",
    "Facebook",
    "Instagram",
    "NhacCuaTui",
    "Shazam",
    "Billboard Việt Nam",
    "Billboard",
    "Netflix",
    "Wayback Machine",
)
GENRES = (
    "pop",
    "rap",
    "hip hop",
    "hip-hop",
    "hiphop",
    "r&b",
    "ballad",
    "edm",
    "bolero",
    "rock",
    "indie",
    "indie pop",
    "jazz",
    "trap",
    "dân ca",
    "nhạc điện tử",
    "cải lương",
    "chèo",
    "soul",
    "disco",
    "dubstep",
    "electro dance",
    "melodic rap",
    "nhạc trữ tình",
    "nhạc trẻ",
    "k-pop",
    "v-pop",
    "lo-fi",
    "funk",
    "house",
    "r&b/soul",
    "soul/r&b",
    "rap/hiphop",
    "pop ballad",
    "nhạc đỏ",
    "nhạc vàng",
    "rap horrorcore",
    "underground rap",
)
ORG_SUFFIX = re.compile(
    rf"(?<!\w)(?:[{UPPER}][\w'’.&-]*\s+){{0,3}}(?:[{UPPER}][\w]*\.|[{UPPER}][\w'’&-]*\s+)(?:Entertainment|Ent\.|Media|Records|Production|Productions|Studio|"
    rf"Studios|Label|Music|Agency|Group|Corporation|Company|Audio-Video)(?!\w)"
)
ORG_PREFIX = re.compile(
    r"(?<!\w)(?:Đài (?:truyền hình|tiếng nói|phát thanh)|Nhà hát|Học viện|Trường (?:Đại học|Cao đẳng|Trung cấp|"
    r"Trung học phổ thông|Trung học cơ sở|Tiểu học|Trung học)|Trung học phổ thông|Đại học|Nhạc viện|Công ty|Hãng phim|"
    r"Trung tâm|Báo|Tạp chí|Tổ chức|Phòng trà|Trung ương)\s+(?=[" + UPPER + r"0-9])",
    re.I,
)
COLLECTIVE_CUE = re.compile(
    rf"(?:nhóm nhạc(?: nam| nữ)?|ban nhạc|nhóm nhảy|band|tổ đội|nhóm(?: nhạc)?[^.;\n]{{0,30}}?(?:mang tên|lấy tên là|tên là|có tên))\s+[\"“]?(?P<name>{NAME})"
)
COLLECTIVE_SUFFIX = re.compile(rf"(?<!\w)(?:{WORD}\s+){{1,3}}(?:Band|Crew|Squad)(?!\w)")
ORG_CUE = re.compile(
    rf"(?:công ty(?: giải trí| quản lý| quản lý tài năng)?|hãng đĩa|hãng thu âm|nhãn đĩa|nhãn hàng|thương hiệu)\s+"
    rf"(?P<name>{NAME})"
)
COMPETITION_CUE = re.compile(
    r"(?:chương trình(?: truyền hình)?(?: thực tế)?(?: âm nhạc)?|cuộc thi(?: âm nhạc| hát| ca hát)?(?: quy mô [\w ]{0,20}? như)?|"
    r"giải đấu|game ?show|gameshow|show)\s+(?=[\"“" + UPPER + r"0-9])"
)
ALBUM_TITLE = re.compile(
    r"(?:album|EP|mixtape|đĩa mở rộng)(?:\s+(?:phòng thu|đầu tay|thứ \w+|tổng hợp|mới|solo|tiếp theo|cuối cùng))*"
    r"(?:\s+(?:mang tên|có tên|tên là|tên|là))?\s+(?=[" + UPPER + r"0-9])"
)
LIST_SECTION = re.compile(r"tác phẩm|sáng tác|bài hát|ca khúc|đĩa đơn|album|danh sách đĩa nhạc|EP", re.I)
SONG_LIST = re.compile(
    r"(?:ca khúc|bài hát|đĩa đơn|single|tác phẩm|bản hit|bản nhạc)(?:\s+(?:cũ|nổi tiếng|quen thuộc|hit|đình đám))*"
    r"(?:\s+(?:được \w+ (?:cover |thể hiện |trình bày )?lại\s+)?(?:như|gồm|gồm có|là))?\s*:?\s+(?=["
    + UPPER
    + r"0-9])",
    re.I,
)
ARTIST_CUE = re.compile(
    rf"(?:ca sĩ|nữ ca sĩ|nam ca sĩ|nhạc sĩ|rapper|nữ rapper|nam rapper|nhà sản xuất|DJ|đạo diễn|diễn viên|"
    rf"nghệ sĩ|NSƯT|NSND|MC|huấn luyện viên|giám khảo|thí sinh|ca sĩ trẻ|giọng ca)\s+(?P<name>{NAME})"
)
STOPWORDS = {
    "và",
    "do",
    "của",
    "vào",
    "tại",
    "với",
    "năm",
    "khi",
    "để",
    "ở",
    "trong",
    "cùng",
    "nhưng",
    "được",
    "đã",
    "là",
    "mà",
    "thì",
    "sau",
    "trên",
    "từ",
    "cho",
    "bởi",
    "đến",
    "này",
    "đó",
    "vì",
    "nên",
    "các",
    "những",
    "một",
    "như",
    "khiến",
    "giúp",
    "lúc",
    "ngày",
    "tháng",
    "hay",
    "hoặc",
    "còn",
    "đều",
    "lại",
    "ra",
    "đang",
    "sẽ",
    "có",
    "phát",
    "thuộc",
    "ngay",
    "mùa",
    "lần",
    "bên",
    "qua",
    "về",
    "theo",
    "nhằm",
    "trước",
    "sẽ",
    "kết",
    "giành",
}
TITLE_STOP = {
    "vào",
    "với",
    "gồm",
    "bao",
    "do",
    "tại",
    "năm",
    "và",
    "được",
    "đã",
    "nhưng",
    "sau",
    "khi",
    "phát",
    "trong",
    "là",
    "của",
    "cùng với",
    "nằm",
    "đạt",
    "giúp",
    "kèm",
    "thuộc",
    "ra",
}
ORG_TAIL = {
    "nhạc",
    "thuật",
    "hình",
    "thanh",
    "ảnh",
    "gia",
    "hiệp",
    "văn",
    "kịch",
    "múa",
    "phim",
    "hóa",
    "học",
    "thông",
    "khấu",
    "nhân",
    "lập",
    "tế",
    "nghiệp",
    "luận",
    "chí",
}
ROLE_WORDS = {
    "đạo diễn",
    "nghệ sĩ",
    "ca sĩ",
    "nhạc sĩ",
    "rapper",
    "cố vấn",
    "khách mời",
    "giọng ca",
    "huấn luyện viên",
    "giám khảo",
    "thí sinh",
    "việt nam",
    "hàn quốc",
    "nhật bản",
    "trung quốc",
    "thái lan",
    "hoa kỳ",
    "mỹ",
    "anh",
    "pháp",
    "đức",
    "the",
    "intro",
}
CONNECTORS = {"de", "van", "von", "da", "del", "le", "la", "of", "the", "&", "-", "–", "x", "và", "ft.", "và"}
QUOTED = re.compile(r'(?P<open>["“‘]|\'\')\s*(?P<title>[^"”’\n]{1,90}?)\s*(?P<close>["”’]|\'\')')
STOP_TITLE = re.compile(r"^(?:[a-zà-ỹđ\s,]+)$")

ALBUM_LEFT = re.compile(
    r"(?:album|EP|đĩa mở rộng|mixtape|tuyển tập|đĩa than)(?:\s+(?:phòng thu|đầu tay|thứ \w+))*\s*$", re.I
)
SKIP_LEFT = re.compile(
    r"(?:phim|bộ phim|vở|giải|hạng mục|chiến dịch|dự án|podcast|biệt danh|nghệ danh|tên gọi|cách gọi|"
    r"danh hiệu|chủ đề|khẩu hiệu|series|chương trình|cuộc thi|sự kiện|đêm nhạc|concert|liveshow|tour|"
    r"tác phẩm văn học|cuốn|sách|nhân vật|vai|là|như|gọi là|mang tên|tên là)\s*$",
    re.I,
)

# Relation triggers.
COACH_TEAM = re.compile(
    r"(?:(?<!nghiêng )(?<!thuộc )về|chọn|gia nhập|vào|thuộc|là thành viên của|tham gia|đầu quân vào|trở thành thành viên của|nằm trong)\s+"
    r"(?:với\s+)?(?:đội|team)\s+(?:của\s+)?(?:cặp đôi\s+(?:nghệ sĩ\s+|huấn luyện viên\s+)?)?(?:huấn luyện viên|HLV|cố vấn|nữ ca sĩ|ca sĩ|rapper|nhạc sĩ)?\s*$",
    re.I,
)
COACH_TEAM_NOUN = re.compile(
    r"(?:đội|team)\s+(?:của\s+)?(?:huấn luyện viên|HLV|cố vấn)\s*$|thí sinh\s+(?:của|thuộc)\s+(?:đội\s+)?(?:huấn luyện viên\s+)?$",
    re.I,
)
COACH_SAVE = re.compile(r"(?:được|nhờ)\s*$", re.I)
COACH_SAVE_AFTER = re.compile(r"^\s*(?:tung|bấm|sử dụng|dùng)\s+(?:chiếc\s+)?nón vàng", re.I)
STUDENT_OF = re.compile(
    r"(?:học trò|đệ tử|môn đệ)\s+(?:cưng\s+)?(?:của\s+)?(?:nhạc sĩ\s+|ca sĩ\s+|thầy\s+|cô\s+)?$|"
    r"(?:theo học|học)\s+(?:nhạc|thanh nhạc|sáng tác|đàn|piano|guitar)?\s*(?:với\s+)?(?:thầy|cô|nhạc sĩ|ca sĩ|NSƯT|NSND)\s+$|"
    r"(?:được|nhờ)\s+(?:nhạc sĩ\s+|ca sĩ\s+|thầy\s+|cô\s+)?$",
    re.I,
)
STUDENT_AFTER = re.compile(
    r"^\s*(?:đào tạo|dìu dắt|huấn luyện|hướng dẫn|dạy|truyền nghề|chỉ dạy|phát hiện và đào tạo)", re.I
)
TEACHER_LIST = re.compile(r"(?:học trò|thí sinh)[^.\n]{0,80}?(?:có thể kể đến|gồm|là|như)\s*:?\s*$", re.I)

MANAGEMENT = re.compile(
    r"(?:ca sĩ|nghệ sĩ|thành viên)\s+độc quyền\s+(?:đầu tiên\s+)?(?:của|cho|thuộc)\s+(?:công ty\s+(?:giải trí\s+|quản lý\s+)?)?$|"
    r"ký(?: kết)?\s+hợp đồng\s+(?:độc quyền\s+|quản lý\s+|nghệ sĩ\s+)?(?:\d+\s+năm\s+)?(?:với|cùng)\s+(?:công ty\s+(?:giải trí\s+|quản lý(?: tài năng)?\s+)?)?$|"
    r"ký\s+hợp đồng\s+(?:độc quyền\s+|quản lý\s+)?(?:với|cùng)\s+công ty\s+(?:giải trí\s+|quản lý(?: tài năng)?\s+)?$|"
    r"đầu quân\s+(?:về|cho|vào)\s+(?:công ty\s+(?:giải trí\s+|quản lý\s+)?)?$|"
    r"(?:dưới|thuộc|trực thuộc)\s+(?:sự\s+)?quản lý\s+(?:của\s+)?(?:công ty\s+)?$|"
    r"(?:được\s+)?quản lý\s+bởi\s+(?:công ty\s+)?$|"
    r"(?:trực thuộc|thuộc)\s+công ty\s+(?:giải trí\s+|quản lý\s+)?$|"
    r"rời\s+(?:khỏi\s+)?công ty\s+(?:giải trí\s+|quản lý\s+)?$|"
    r"hoạt động\s+(?:dưới|cho|tại)\s+(?:trướng\s+)?(?:công ty\s+(?:giải trí\s+|quản lý\s+)?)?$|"
    r"(?:chấm dứt|kết thúc|thanh lý)\s+(?:hợp đồng|quan hệ hợp tác)(?:\s+\w+){0,2}\s+(?:với|cùng)\s+(?:công ty\s+)?$|"
    r"(?:chính thức\s+)?hợp tác\s+với\s+(?:công ty\s+(?:giải trí\s+|quản lý\s+)?)?$|"
    r"gia nhập\s+(?:công ty\s+(?:giải trí\s+|quản lý\s+)?)$|"
    r"nghệ sĩ\s+(?:của|thuộc)\s+(?:công ty\s+)?$",
    re.I,
)
LABEL_CONTEXT = re.compile(r"(?:hãng đĩa|hãng thu âm|nhãn đĩa|label)\s+$", re.I)
ORG_FIRST_MANAGEMENT = re.compile(r"^\s*(?:và|cùng)\s+$", re.I)
ORG_FIRST_AFTER = re.compile(r"^\s*(?:cùng\s+)?(?:thông báo|xác nhận)\s+(?:chấm dứt|kết thúc)", re.I)

PERFORMANCE_VERB = (
    r"(?:song ca|hát đôi|hát|hòa giọng|góp giọng|biểu diễn|trình diễn|thể hiện|trình bày|đứng chung sân khấu)"
)
ROLE_PREFIX = r"(?:(?:các\s+)?(?:ca sĩ|nghệ sĩ|nữ ca sĩ|nam ca sĩ|rapper|nữ rapper|nam rapper|nhạc sĩ)(?:\s+(?:khác\s+)?như)?\s+)?"
PERFORM_WITH_BEFORE = re.compile(
    rf"{PERFORMANCE_VERB}(?P<gap>(?:\s+[^.;!?\n]{{0,150}}?)?)\s+(?:cùng(?:\s+với)?|với)\s+{ROLE_PREFIX}$",
    re.I,
)
SINGLE_PIECE = re.compile(r"[\"“]|ca khúc|bài hát|tiết mục|bản|phần thi|màn", re.I)
MANY_PIECES = re.compile(
    r"\d+\s+(?:bài hát|ca khúc|tiết mục)|nhiều|các (?:ca khúc|bài hát|tiết mục)|một số|buổi|đêm nhạc|concert|liveshow|tour",
    re.I,
)
PERFORMANCE_OF = re.compile(
    r"(?:màn trình diễn|phần trình diễn|tiết mục|phần thi)\s+[^.;\n]{0,60}?\s+của\s+$", re.I
)
FEATURING_IN_VIDEO = re.compile(
    r"(?:video âm nhạc|MV|tiết mục|màn trình diễn|bản phối|phiên bản)[^.;\n]{0,80}?với sự tham gia của\s+"
    + r"(?:(?:các\s+)?(?:ca sĩ|nghệ sĩ|rapper)\s+)?$",
    re.I,
)
TOGETHER_BEFORE = re.compile(r"(?:cùng(?:\s+với)?|với)\s+" + ROLE_PREFIX + "$", re.I)
PERFORM_AFTER = re.compile(
    rf"^\s*(?:,\s*)?(?:để\s+|đã\s+|cùng nhau\s+|cùng\s+)?(?:{PERFORMANCE_VERB}|tham gia tiết mục|tham gia\s+(?:cùng\s+)?(?:với\s+)?[^.\n]{{0,40}}?để\s+hòa giọng)",
    re.I,
)
FEATURE_VOCAL = re.compile(r"với sự góp giọng của\s+(?:(?:nam|nữ)\s+)?(?:rapper|ca sĩ|nghệ sĩ)?\s*$", re.I)
PERFORMED_BY = re.compile(r"(?:do|của)\s+$", re.I)
JOINT_TOGETHER = re.compile(
    r"(?:cả hai|hai nghệ sĩ|cả hai nghệ sĩ|hai người)[^.\n]{0,30}?cùng nhau\s+(?:biểu diễn|trình diễn|song ca|hát)",
    re.I,
)
COLLAB_ONLY = re.compile(r"kết hợp|hợp tác|\bft\b|feat|phát hành|ra mắt|sản xuất", re.I)

EXCLUSIVE_BETWEEN = re.compile(
    r"^\s*(?:đã\s+|vốn\s+)?(?:viết|sáng tác|chắp bút)(?:\s+(?:để|nên))?\s+(?:dành\s+)?riêng\s+cho\s+(?:ca sĩ\s+|nghệ sĩ\s+|giọng ca\s+)?$|"
    r"^\s*(?:sáng tác|viết)\s+[^.;\n]{0,60}?(?:dành\s+)?riêng\s+cho\s+(?:ca sĩ\s+|nghệ sĩ\s+)?$|"
    r"^\s*dành riêng cho\s+$",
    re.I,
)
NEGATED = re.compile(
    r"(?:không phải|chưa từng|phủ nhận|phủ định|tin đồn|dự kiến|dự định|từ chối|không\s+(?:còn|được|hề))",
    re.I,
)
PRONOUN = re.compile(
    r"(?<!\w)(?:anh|cô|ông|bà|chị|nam ca sĩ|nữ ca sĩ|nam rapper|nữ rapper|nữ nghệ sĩ|nam nghệ sĩ|anh ấy|cô ấy)(?!\w)",
    re.I,
)
CLAUSE_END = re.compile(r"[.!?;]\s|\n")


class Extraction:
    """Predicted spans, links and relations in the career annotation CSV layout."""

    def __init__(self, text):
        self.text = text
        self.entities = {}
        self.links = {}
        self.relations = set()

    def mention(self, start, end, kind):
        key = start, end, kind
        if key not in self.entities:
            self.entities[key] = {
                "id": f"e{len(self.entities) + 1}",
                "type": kind,
                "start": start,
                "end": end,
                "text": self.text[start:end],
            }
        return self.entities[key]["id"]

    def relate(self, kind, left, right):
        if left == right:
            return
        if kind in SYMMETRIC:
            left, right = sorted((left, right))
        self.relations.add((kind, left, right))

    def row(self):
        return {
            "entities_json": json.dumps(list(self.entities.values()), ensure_ascii=False),
            "links_json": json.dumps(
                [{"entity": k, "target": v} for k, v in self.links.items()], ensure_ascii=False
            ),
            "relations_json": json.dumps(
                [{"type": k, "source": a, "target": b} for k, a, b in sorted(self.relations)],
                ensure_ascii=False,
            ),
        }


def _clean_name(value):
    value = value.strip(" ,.;:()[]\"“”'’")
    words = value.split()
    while words and words[-1].lower() in {
        "và",
        "cùng",
        "với",
        "của",
        "là",
        "trong",
        "tại",
        "từ",
        "năm",
        "cho",
    }:
        words.pop()
    return " ".join(words)


def _bounded(text, surface):
    if not surface:
        return []
    pattern = r"(?<!\w)" + re.escape(surface) + r"(?!\w)"
    return [(m.start(), m.end()) for m in re.finditer(pattern, text)]


TOKEN = re.compile(r"\S+")
SURNAMES = {
    "Nguyễn",
    "Trần",
    "Lê",
    "Phạm",
    "Hoàng",
    "Huỳnh",
    "Phan",
    "Vũ",
    "Võ",
    "Đặng",
    "Bùi",
    "Đỗ",
    "Ngô",
    "Dương",
    "Lý",
    "Đinh",
    "Trương",
    "Đoàn",
    "Lưu",
    "Khổng",
    "Quách",
    "Tạ",
    "Triệu",
    "Lại",
    "Tăng",
    "Diệp",
    "Phùng",
    "Kiều",
    "Ông",
    "Hồ",
    "Lâm",
    "Châu",
    "Cao",
    "Mai",
    "Hà",
    "Thái",
    "Tô",
    "Văn",
    "Mạc",
    "Ninh",
    "Lương",
    "Đàm",
    "Trịnh",
}
SHORT_SURNAME_RISK = {"Hồ", "Lâm", "Châu", "Cao", "Mai", "Hà", "Thái", "Tô", "Văn", "Ninh", "Lương", "Đàm"}
PLACE_OR_TITLE = re.compile(
    r"(?:Thành phố|TP\.?|Tỉnh|tỉnh|Quận|quận|Huyện|huyện|đường|Đường|phố|Bác|Chủ tịch|Đoàn TNCS|Trường|trường|"
    r"Trung học phổ thông|Đại học|Giải|giải|Cúp|cúp|Sân vận động)\s*$"
)
PERSON_NAME = re.compile(
    rf"(?<![\w])(?P<name>(?:{'|'.join(sorted(SURNAMES, key=len, reverse=True))})(?:[ ]+[{UPPER}][\w]*){{1,3}})(?![\w])"
)
TIME_WORDS = {
    "năm",
    "tháng",
    "ngày",
    "sau",
    "trong",
    "tại",
    "khi",
    "đến",
    "từ",
    "vào",
    "cùng",
    "với",
    "đầu",
    "cuối",
    "giữa",
}
TRAILING = ',.;:!?)”"’…'


def _is_upper(token):
    return token[:1].isupper() or token[:1].isdigit()


def _extent(text, start, *, mode, max_words=8):
    """End offset of a name that starts at start.

    `compound` names (organisations) accept a lowercase word only right after a capitalized word, as in
    "Học viện Âm nhạc Quốc gia". `sentence` names (titles, programmes) accept lowercase words until a
    function word. Both stop at punctuation, brackets and sentence breaks.
    """
    end, words, previous_upper = start, 0, False
    for match in TOKEN.finditer(text, start):
        token = match[0]
        if match.start() != start and text[end : match.start()].count("\n"):
            break
        if token in {"–", "-"} and mode == "sentence" and words:
            following = TOKEN.search(text, match.end())
            if following and _is_upper(following[0]) and following.start() - match.end() <= 1:
                end = match.end()
                previous_upper = False
                continue
            break
        bare = token.rstrip(TRAILING)
        if not bare or bare[0] in '("“[':
            break
        if words == 0 and not _is_upper(bare):
            break
        if words and not _is_upper(bare):
            lowered = bare.lower()
            if lowered in (TITLE_STOP if mode == "title" else STOPWORDS):
                break
            if mode == "compound" and not previous_upper:
                break
        end = match.start() + len(bare)
        words += 1
        previous_upper = _is_upper(bare)
        if bare != token or words >= max_words:
            break
    if mode == "compound":
        # Drop trailing lowercase words that are not the second syllable of an organisation noun.
        while True:
            head, _, last = text[start:end].rpartition(" ")
            if not head or _is_upper(last) or last in ORG_TAIL:
                break
            end = start + len(head)
    return end


def _artist_like(surface):
    words = surface.split()
    if (
        not words
        or surface.lower() in ROLE_WORDS
        or words[0].lower() in {"đạo", "cố", "khách", "giọng", "nghệ"}
    ):
        return False
    if words[-1] in {
        "Awards",
        "Award",
        "Festival",
        "Entertainment",
        "Music",
        "Records",
        "Studio",
        "Production",
        "Idol",
    }:
        return False
    if len(words) == 1:
        return len(surface) >= 2 and any(ch.isupper() for ch in surface)
    return all(_is_upper(w) or w.lower() in CONNECTORS for w in words)


def _short_forms(name):
    words = name.split()
    forms = {name}
    if len(words) >= 3:
        forms.add(" ".join(words[-2:]))
    if len(words) >= 2 and name.isascii():
        # Romanized foreign names are often shortened to one part ("Walker", "Kitazawa").
        forms.update(w for w in (words[0], words[-1]) if len(w) >= 4 and _is_upper(w) and w.isalpha())
    return forms


class CareerExtractor:
    def __init__(self, dictionary, development_rows=None):
        self.dictionary = dictionary
        self.gazetteer = defaultdict(set)
        for row in (development_rows or {}).values():
            for item in json.loads(row["entities_json"]):
                if item["type"] in {"Competition", "Organization", "Collective", "Genre"}:
                    self.gazetteer[item["text"]].add(item["type"])
        for name in PLATFORMS:
            self.gazetteer[name].add("Organization")
        self.genres = {match_key(g) for g in GENRES}
        self.gazetteer_names = sorted(
            (name for name, kinds in self.gazetteer.items() if len(kinds) == 1 and len(name) >= 4),
            key=len,
            reverse=True,
        )

    # ------------------------------------------------------------------ NER
    def page_forms(self, window):
        """Name forms of the page subject(s), shortened as articles refer to them."""
        forms = set()
        for identifier in (window or {}).get("related_entity_ids") or ():
            node = self.dictionary.nodes.get(identifier)
            if not node or node["type"] != "Artist":
                continue
            aliases = node.get("aliases") or ()
            if isinstance(aliases, str):
                aliases = [a for a in aliases.split("|") if a]
            for name in (node["name"], *aliases):
                forms.update(_short_forms(name))
        return forms

    def _candidates(self, text, slm_entities, window=None):
        found = []  # (priority, start, end, type)

        def add(priority, start, end, kind):
            surface = text[start:end]
            if not surface or surface.strip() != surface:
                return
            if kind == "Artist" and not _artist_like(surface):
                return
            found.append((priority, start, end, kind))

        for name in self.gazetteer_names:
            kind = next(iter(self.gazetteer[name]))
            for start, end in _bounded(text, name):
                add(0, start, end, kind)
        for name in self.page_forms(window):
            for start, end in _bounded(text, name):
                add(0, start, end, "Artist")
        for match in BROADCASTERS.finditer(text):
            add(0, match.start(), match.end(), "Organization")
        for match in QUOTED.finditer(text):
            title = match["title"]
            start = match.start("title")
            left = text[max(0, match.start() - 40) : match.start()]
            if len(title.strip()) < 2 or not any(ch.isalpha() for ch in title) or len(title) > 80:
                continue
            if re.search(r"(?:Anh trai|Em xinh|Tinh hà|Chị đẹp)\s*$", left) or SKIP_LEFT.search(left):
                continue
            version = re.search(
                r"\s*\((?:ft\.|feat|intro|outro|phiên bản|remix|version|live|acoustic|interlude)[^)]*\)\s*$",
                title,
                re.I,
            )
            if version:
                title = title[: version.start()]
            kind = "Album" if ALBUM_LEFT.search(left) else "Song"
            if (
                STOP_TITLE.match(title)
                and kind == "Song"
                and not re.search(r"(?:ca khúc|bài hát|đĩa đơn|single|MV|tiết mục|bản)\s*$", left, re.I)
            ):
                continue
            add(1, start, start + len(title), kind)
        for cue in ALBUM_TITLE.finditer(text):
            if text[cue.end()] in '"“':
                continue
            end = _extent(text, cue.end(), mode="title", max_words=10)
            if end > cue.end():
                add(1, cue.end(), end, "Album")
        hierarchy = " / ".join((window or {}).get("section_hierarchy") or ())
        if LIST_SECTION.search(hierarchy):
            kind = "Album" if re.search(r"album|EP\b", hierarchy.split(" / ")[-1], re.I) else "Song"
            heading = ((window or {}).get("section_hierarchy") or [""])[-1]
            offset = 0
            lines = []
            for line in text.split("\n"):
                stripped = line.strip()
                if (
                    stripped
                    and stripped != heading
                    and len(stripped) <= 80
                    and len(stripped.split()) <= 14
                    and _is_upper(stripped)
                    and not stripped[0].isdigit()
                    and not stripped.endswith((".", ":"))
                    and "\t" not in stripped
                ):
                    lines.append((offset + line.find(stripped), stripped))
                offset += len(line) + 1
            if len(lines) >= 3:
                for begin, stripped in lines:
                    title = stripped
                    while True:
                        credit = re.search(
                            r"\s*\((?:[^)]*(?: - |, | & |ft\.|feat)[^)]*|thơ [^)]*|Gốc:[^)]*|nhạc [^)]*|\d{4}|tác phẩm [^)]*)\)\s*$",
                            title,
                        )
                        if not credit:
                            break
                        title = title[: credit.start()]
                    add(1, begin, begin + len(title), kind)
        for cue in SONG_LIST.finditer(text):
            items, cursor = [], cue.end()
            while cursor < len(text) and len(items) < 12:
                if text[cursor] in '"“':
                    break
                end = _extent(text, cursor, mode="sentence", max_words=10)
                if end <= cursor:
                    break
                rest = text[end : end + 6]
                items.append((cursor, end, rest))
                sep = re.match(r"\s*(?:,|và|;)\s*(?:và\s+)?", rest)
                if not sep or rest.startswith(("...", " ,...", ",...")):
                    break
                cursor = end + sep.end()
                if cursor < len(text) and not _is_upper(text[cursor]):
                    break
            # Wikipedia link anchors keep a space before following punctuation: a single unquoted title
            # counts only in that layout; lists need two or more items.
            if len(items) >= 2 or (items and re.match(r"\s[,.\-–]", items[0][2])):
                for start, end, _ in items:
                    add(1, start, end, "Album" if re.match(r"(?i)album|EP", cue[0]) else "Song")
        for span in self.dictionary.spans(text):
            kind = span["type"]
            if kind == "Artist":
                add(2, span["start"], span["end"], kind)
            elif kind == "Genre" and match_key(span["surface"]) in self.genres:
                add(2, span["start"], span["end"], kind)
            elif kind in {"Song", "Album"}:
                left = text[max(0, span["start"] - 25) : span["start"]]
                cue = (
                    r"(?:ca khúc|bài hát|đĩa đơn|single|MV|tiết mục)\s*$"
                    if kind == "Song"
                    else ALBUM_LEFT.pattern
                )
                if re.search(cue, left, re.I) and span["surface"][:1].isupper():
                    add(2, span["start"], span["end"], kind)
        for genre in self.genres:
            for match in re.finditer(r"(?<!\w)" + re.escape(genre) + r"(?!\w)", text, re.I):
                surface = text[match.start() : match.end()]
                if (
                    genre in {"house", "soul", "funk", "rock", "pop", "indie", "rap"}
                    and surface[:1].isupper()
                ):
                    continue
                add(3, match.start(), match.end(), "Genre")
        for match in ORG_SUFFIX.finditer(text):
            if re.match(r"\s+(?:Awards?|Festival|Fest)\b", text[match.end() :]):
                continue
            tail = re.match(
                rf"(?:\s+(?!Awards?\b|Festival\b)[{UPPER}][\w'’&-]*){{1,2}}(?=[\s,.;)]|$)",
                text[match.end() :],
            )
            add(3, match.start(), match.end() + (tail.end() if tail else 0), "Organization")
        for match in ORG_PREFIX.finditer(text):
            if _is_upper(match[0]):
                end = _extent(text, match.end(), mode="compound", max_words=8)
                if end > match.end():
                    add(3, match.start(), end, "Organization")
        for match in COMPETITION_CUE.finditer(text):
            start = match.end()
            if text[start] in '"“':
                continue
            end = _extent(text, start, mode="sentence", max_words=8)
            year = re.search(r"\s+(?:19|20)\d\d$", text[start:end])
            if year:
                end = start + year.start()
            surface = text[start:end]
            if len(surface.split()) >= 2 or (len(surface) >= 4 and not surface.istitle()):
                add(3, start, end, "Competition")
        for match in COLLECTIVE_SUFFIX.finditer(text):
            add(3, match.start(), match.end(), "Collective")
        for pattern, kind in (
            (COLLECTIVE_CUE, "Collective"),
            (ORG_CUE, "Organization"),
            (ARTIST_CUE, "Artist"),
        ):
            for match in pattern.finditer(text):
                name = _clean_name(match["name"])
                if len(name) < 2:
                    continue
                start = match.start("name") + match["name"].find(name)
                add(4, start, start + len(name), kind)
        for item in slm_entities or ():
            if item.get("type") == "Artist":
                add(5, item["start"], item["end"], "Artist")
        # Names joined to a performance trigger: "song ca với A", "cùng với A và B để hòa giọng".
        for match in re.finditer(
            rf"(?:{PERFORMANCE_VERB}[^.;\n]{{0,60}}?\s(?:cùng(?:\s+với)?|với)|cùng(?:\s+với)?)\s+{ROLE_PREFIX}(?P<names>{NAME}(?:\s*(?:,|và|&)\s*{NAME}){{0,6}})(?P<after>[^.;\n]{{0,40}})",
            text,
            re.I,
        ):
            if not re.search(PERFORMANCE_VERB, match[0], re.I):
                continue
            for name in re.finditer(NAME, match["names"]):
                start = match.start("names") + name.start()
                surface = _clean_name(name[0])
                if _artist_like(surface) and surface.split()[0].lower() not in TIME_WORDS:
                    add(6, start, start + len(surface), "Artist")
        # Vietnamese personal names: a family name followed by capitalized given names.
        for match in PERSON_NAME.finditer(text):
            name = match["name"]
            begin = match.start()
            previous = re.search(rf"([{UPPER}][\w]*)[ ]+$", text[max(0, begin - 30) : begin])
            if previous:
                # A family name inside a longer capitalized name ("Soobin Hoàng Sơn") extends it leftwards.
                begin -= len(previous.group(0))
                name = text[begin : match.end()]
            words = name.split()
            if words[0] in SHORT_SURNAME_RISK and len(words) < 3:
                continue
            if PLACE_OR_TITLE.search(text[max(0, match.start() - 25) : match.start()]) or name in {
                "Hồ Chí Minh",
                "Hà Nội",
                "Hà Nam",
                "Hà Tĩnh",
                "Hà Giang",
                "Cao Bằng",
                "Lâm Đồng",
                "Châu Á",
                "Châu Âu",
                "Thái Lan",
                "Thái Bình",
                "Thái Nguyên",
            }:
                continue
            add(6, begin, match.end(), "Artist")
        for match in re.finditer(r"(?:nhóm|ban nhạc|nhóm nhạc)\s+(?P<name>[\w.]+)", text):
            name = match["name"].rstrip(".")
            if sum(ch.isupper() or ch.isdigit() for ch in name) >= 2 and len(name) >= 3:
                add(4, match.start("name"), match.start("name") + len(name), "Collective")
        return found

    def entities(self, text, slm_entities=(), window=None):
        chosen = []

        def free(start, end):
            return not any(start < e and s < end for s, e, _ in chosen)

        for priority, start, end, kind in sorted(
            self._candidates(text, slm_entities, window), key=lambda c: (c[0], -(c[2] - c[1]), c[1])
        ):
            if free(start, end):
                chosen.append((start, end, kind))
        # Capitalized names coordinated with a known artist are artists too: "A, B và C" (both directions).
        for _ in range(3):
            added = False
            for start, end, kind in sorted(chosen):
                if kind != "Artist":
                    continue
                left = re.search(
                    rf"(?:^|[,(]\s*|(?:và|cùng|với|như|gồm)\s+)(?P<name>{NAME})\s*(?:,|và|&)\s*$",
                    text[max(0, start - 80) : start],
                )
                if not left:
                    continue
                offset = max(0, start - 80)
                begin, stop = offset + left.start("name"), offset + left.end("name")
                surface = text[begin:stop]
                if (
                    _artist_like(surface)
                    and surface.split()[0].lower() not in TIME_WORDS
                    and not any(w.isdigit() for w in surface.split())
                    and free(begin, stop)
                ):
                    chosen.append((begin, stop, "Artist"))
                    added = True
            if not added:
                break
        for _ in range(3):
            added = False
            for start, end, kind in sorted(chosen):
                if kind != "Artist":
                    continue
                right = re.match(
                    r"\s*(?:,|và|&|cùng với|cùng)\s*(?:và\s+)?(?:(?:nữ |nam )?(?:rapper|ca sĩ|nghệ sĩ|nhạc sĩ)\s+)?",
                    text[end:],
                )
                if right and right.end() > 0 and end + right.end() < len(text):
                    begin = end + right.end()
                    stop = _extent(text, begin, mode="compound", max_words=4)
                    surface = text[begin:stop]
                    if (
                        stop > begin
                        and _artist_like(surface)
                        and surface.lower() not in STOPWORDS
                        and free(begin, stop)
                    ):
                        chosen.append((begin, stop, "Artist"))
                        added = True
            if not added:
                break
        # Every exact repeat of an accepted surface takes the same type.
        surfaces = {(text[s:e], k) for s, e, k in chosen}
        for surface, kind in sorted(surfaces, key=lambda x: -len(x[0])):
            for start, end in _bounded(text, surface):
                if free(start, end):
                    chosen.append((start, end, kind))
        return sorted(chosen)

    # ------------------------------------------------------------------- EL
    def link(self, extraction):
        anchored = set()
        for item in extraction.entities.values():
            target, _, _ = self.dictionary.resolve(item["text"], item["type"], fuzzy=False)
            if target:
                extraction.links[item["id"]] = target
                anchored.add(target)
        for item in extraction.entities.values():
            if item["id"] in extraction.links:
                continue
            target, _, _ = self.dictionary.resolve(item["text"], item["type"], context=anchored, fuzzy=False)
            if target:
                extraction.links[item["id"]] = target
        # Short forms inherit the link of a longer same-type mention that ends with them.
        for item in extraction.entities.values():
            if item["id"] in extraction.links or item["type"] != "Artist":
                continue
            heads = {
                extraction.links[other["id"]]
                for other in extraction.entities.values()
                if other["id"] in extraction.links
                and other["type"] == "Artist"
                and other["text"] != item["text"]
                and other["text"].endswith(" " + item["text"])
            }
            if len(heads) == 1:
                extraction.links[item["id"]] = heads.pop()
        return extraction

    # ------------------------------------------------------------------- RE
    def _artist_mentions(self, extraction):
        return sorted(
            (m for m in extraction.entities.values() if m["type"] == "Artist"), key=lambda m: m["start"]
        )

    def _identity(self, extraction, mention):
        return extraction.links.get(mention["id"]) or match_key(mention["text"])

    def _subject(self, extraction, window, position):
        """Resolve a pronoun or omitted subject to the page subject, else the closest earlier artist."""
        artists = self._artist_mentions(extraction)
        page = set(window.get("related_entity_ids") or ())
        forms = self.page_forms(window)
        page_mentions = [m for m in artists if extraction.links.get(m["id"]) in page or m["text"] in forms]
        if page_mentions:
            before = [m for m in page_mentions if m["start"] < position]
            return (before or page_mentions)[-1 if before else 0]
        text = extraction.text
        before = [m for m in artists if m["end"] <= position]
        # A sentence-initial artist is the usual antecedent of a later pronoun subject.
        initial = [
            m
            for m in before
            if re.search(
                r"(?:^|[.!?]\s+|\n\s*)(?:(?:Năm|Tháng|Ngày|Sau đó|Đến)[^,]{0,25},\s*)?$", text[: m["start"]]
            )
        ]
        if initial:
            return initial[-1]
        if before:
            return before[-1]
        counts = Counter(self._identity(extraction, m) for m in artists)
        if counts:
            top = counts.most_common(1)[0][0]
            return next(m for m in artists if self._identity(extraction, m) == top)
        return None

    def _clause_bounds(self, text, start, end):
        left = max([m.end() for m in CLAUSE_END.finditer(text, 0, start)] or [0])
        right = CLAUSE_END.search(text, end)
        return left, right.start() if right else len(text)

    def _actor_before(self, extraction, window, text, position, limit=160):
        """Nearest artist before position in the same clause, else a pronoun-resolved subject."""
        left, _ = self._clause_bounds(text, position, position)
        artists = [
            m for m in self._artist_mentions(extraction) if left <= m["start"] and m["end"] <= position
        ]
        between_ok = []
        for m in reversed(artists):
            gap = text[m["end"] : position]
            if len(gap) <= limit and not re.search(r"\b(?:còn|trong khi|nhưng)\b", gap):
                between_ok.append(m)
                break
        if between_ok:
            actor = between_ok[0]
            if any(
                m["type"] in {"Collective", "Organization"}
                and actor["end"] <= m["start"]
                and m["end"] <= position
                for m in extraction.entities.values()
            ):
                return None
            return actor
        segment = text[left:position]
        if (
            PRONOUN.search(segment)
            or not segment.strip()
            or re.match(r"^\s*(?:Sau|Năm|Tháng|Ngày|Đến|Cùng|Tại|Trong)\b", segment)
        ):
            return self._subject(extraction, window, position)
        return None

    def relations(self, extraction, window):
        text = extraction.text
        if NEGATED.search(text) is None:
            negated = lambda a, b: False  # noqa: E731
        else:

            def negated(a, b):
                lo, hi = self._clause_bounds(text, min(a, b), max(a, b))
                return bool(NEGATED.search(text[lo:hi]))

        artists = self._artist_mentions(extraction)
        organizations = [m for m in extraction.entities.values() if m["type"] == "Organization"]

        def canonical(mention):
            """Earliest mention of the same entity, so endpoints use the fullest first reference."""
            identity = self._identity(extraction, mention)
            same = [
                m
                for m in extraction.entities.values()
                if m["type"] == mention["type"]
                and (
                    self._identity(extraction, m) == identity
                    or (m["id"] not in extraction.links and m["text"].endswith(" " + mention["text"]))
                )
            ]
            return min(same, key=lambda m: m["start"]) if same else mention

        def relate(kind, a, b):
            if a is None or b is None or a["id"] == b["id"]:
                return
            a, b = canonical(a), canonical(b)
            if self._identity(extraction, a) == self._identity(extraction, b):
                return
            if negated(a["start"], b["start"]):
                return
            extraction.relate(kind, a["id"], b["id"])

        # COACHED_BY: contestant -> coach.
        for coach in artists:
            left = text[max(0, coach["start"] - 90) : coach["start"]]
            after = text[coach["end"] : coach["end"] + 60]
            if COACH_TEAM.search(left) or COACH_TEAM_NOUN.search(left):
                anchor = (
                    coach["start"]
                    - len(left)
                    + (COACH_TEAM.search(left) or COACH_TEAM_NOUN.search(left)).start()
                )
                student = self._actor_before(extraction, window, text, anchor)
                for each in self._list_from(extraction, coach["start"]) or [coach]:
                    relate("COACHED_BY", student, each)
            elif re.search(r"huấn luyện viên\s+(?:của\s+)?(?:cô|anh|mình|em)\s*,?\s*$", left[-40:], re.I):
                relate("COACHED_BY", self._subject(extraction, window, coach["start"]), coach)
            elif re.match(
                r"\s*,\s*người mà\s+(?:anh|cô|em)\s+(?:đã\s+)?(?:quyết định\s+)?(?:gia nhập|về|chọn)",
                after,
                re.I,
            ):
                relate("COACHED_BY", self._subject(extraction, window, coach["start"]), coach)
            elif re.search(r"thí sinh\s+$", left[-12:], re.I) and re.match(
                r"\s*(?:từ|thuộc|của|trong)\s+đội\s+(?:của\s+)?(?:cô|anh|ông|bà)\b", after, re.I
            ):
                relate("COACHED_BY", coach, self._subject(extraction, window, coach["start"]))
            elif COACH_SAVE.search(left[-12:]) and COACH_SAVE_AFTER.search(after):
                student = self._actor_before(
                    extraction, window, text, coach["start"] - len(COACH_SAVE.search(left[-12:]).group())
                )
                relate("COACHED_BY", student, coach)
            elif STUDENT_OF.search(left[-45:]) and (
                not left.rstrip().endswith(("được", "nhờ")) or STUDENT_AFTER.search(after)
            ):
                anchor = coach["start"] - 45 + STUDENT_OF.search(left[-45:]).start()
                student = self._actor_before(extraction, window, text, max(anchor, 0))
                relate("COACHED_BY", student, coach)
            # "X cùng với 2 thí sinh của mình là A và B"; "X ... đào tạo ... học trò ... : A"
            tail = text[coach["end"] : coach["end"] + 160]
            match = re.match(
                r"\s*(?:cùng(?:\s+với)?\s+)?(?:\d+|hai|ba|các)?\s*(?:thí sinh|học trò)\s+(?:của mình|của anh|của cô)\s+(?:là|gồm)\s+",
                tail,
                re.I,
            )
            if match:
                start = coach["end"] + match.end()
                for student in self._list_from(extraction, start):
                    relate("COACHED_BY", student, coach)
            if re.search(r"(?:đào tạo|dìu dắt)", tail[:120]) and TEACHER_LIST.search(
                text[coach["end"] : min(len(text), coach["end"] + 260)]
            ):
                hit = TEACHER_LIST.search(text[coach["end"] : min(len(text), coach["end"] + 260)])
                for student in self._list_from(extraction, coach["end"] + hit.end()):
                    relate("COACHED_BY", student, coach)
        # MANAGED_BY: artist -> organization.
        for org in organizations:
            left = text[max(0, org["start"] - 110) : org["start"]]
            if LABEL_CONTEXT.search(left[-30:]):
                continue
            hit = MANAGEMENT.search(left)
            if hit and not re.search(r"hãng đĩa|hãng thu âm|nhãn đĩa", left[hit.start() :], re.I):
                actor = self._actor_before(extraction, window, text, org["start"] - len(left) + hit.start())
                relate("MANAGED_BY", actor, org)
                continue
            after = text[org["end"] : org["end"] + 80]
            joint = re.match(r"\s*(?:và|cùng)\s+", after)
            if joint:
                partner = next((a for a in artists if a["start"] == org["end"] + joint.end()), None)
                if partner and ORG_FIRST_AFTER.search(text[partner["end"] : partner["end"] + 60]):
                    relate("MANAGED_BY", partner, org)
        # PERFORMED_WITH: symmetric joint performance.
        self._performances(extraction, window, artists, relate)
        # WROTE_EXCLUSIVELY_FOR: writer -> singer.
        for writer, singer in combinations(artists, 2):
            between = text[writer["end"] : singer["start"]]
            if len(between) <= 90 and EXCLUSIVE_BETWEEN.search(between):
                relate("WROTE_EXCLUSIVELY_FOR", writer, singer)
        for match in re.finditer(r"(?:do|của)\s+(?:nhạc sĩ\s+)?", text):
            writer = next((a for a in artists if a["start"] == match.end()), None)
            if not writer:
                continue
            rest = text[writer["end"] : writer["end"] + 70]
            hit = re.match(
                r"\s*(?:đã\s+)?(?:viết|sáng tác|chắp bút)(?:\s+(?:để|nên))?\s+(?:dành\s+)?riêng\s+cho\s+(?:ca sĩ\s+)?",
                rest,
                re.I,
            )
            if hit:
                singer = next((a for a in artists if a["start"] == writer["end"] + hit.end()), None)
                if singer is None and re.match(r"(?:anh|cô|ông|bà)\b", rest[hit.end() :]):
                    singer = self._subject(extraction, window, writer["start"])
                relate("WROTE_EXCLUSIVELY_FOR", writer, singer)
        return extraction

    def _list_from(self, extraction, start):
        """Artists in a comma/và list starting at start."""
        out = []
        cursor = start
        text = extraction.text
        for artist in self._artist_mentions(extraction):
            if artist["start"] < cursor:
                continue
            gap = text[cursor : artist["start"]]
            if out and not re.fullmatch(
                r"\s*(?:,|và|cùng|với|&|cùng với)?\s*(?:,\s*)?(?:và\s+)?(?:(?:nữ |nam )?(?:rapper|ca sĩ|nghệ sĩ|nhạc sĩ)\s+)?",
                gap,
            ):
                break
            if not out and gap.strip(" :"):
                break
            out.append(artist)
            cursor = artist["end"]
        return out

    def _performances(self, extraction, window, artists, relate):
        text = extraction.text
        groups = []
        for artist in artists:
            if any(artist is g[1] for g in groups if len(g) > 1):
                continue
            left = text[max(0, artist["start"] - 200) : artist["start"]]
            hit = PERFORM_WITH_BEFORE.search(left)
            if (
                hit
                and not COLLAB_ONLY.search(hit["gap"])
                and not any(
                    m["start"] >= artist["start"] - len(left) + hit.start("gap")
                    and m["end"] <= artist["start"]
                    for m in artists
                )
            ):
                anchor = artist["start"] - len(left) + hit.start()
                actor = self._actor_before(extraction, window, text, anchor)
                members = self._list_from(extraction, artist["start"])
                if MANY_PIECES.search(hit["gap"]) or not SINGLE_PIECE.search(hit["gap"]):
                    # One artist performing several pieces with each guest: a star, not a clique.
                    groups.extend([actor, member] for member in members)
                else:
                    groups.append([actor, *members])
                continue
            performance = PERFORMANCE_OF.search(left[-90:])
            if performance:
                tail = re.match(r"\s*cùng(?:\s+với)?\s+" + ROLE_PREFIX, text[artist["end"] :], re.I)
                if tail:
                    partners = self._list_from(extraction, artist["end"] + tail.end())
                    if partners:
                        groups.append([artist, *partners])
                        continue
            video = FEATURING_IN_VIDEO.search(left)
            if video:
                anchor = artist["start"] - len(left) + video.start()
                actor = self._actor_before(extraction, window, text, anchor)
                groups.append([actor, *self._list_from(extraction, artist["start"])])
                continue
            feature = FEATURE_VOCAL.search(left)
            if feature:
                anchor = artist["start"] - len(left) + feature.start()
                actor = self._actor_before(extraction, window, text, anchor)
                groups.append([actor, artist])
                continue
            together = TOGETHER_BEFORE.search(left[-30:])
            if together:
                members = self._list_from(extraction, artist["start"])
                end = members[-1]["end"] if members else artist["end"]
                after = text[end : end + 90]
                if PERFORM_AFTER.search(after) and not COLLAB_ONLY.search(after[:25]):
                    anchor = (
                        artist["start"] - 30 + together.start()
                        if len(left) >= 30
                        else artist["start"] - len(left) + together.start()
                    )
                    actor = self._actor_before(extraction, window, text, anchor)
                    groups.append([actor, *members])
        # "A, B và C (cùng) song ca / trình diễn / thể hiện ..."
        for artist in artists:
            members = self._list_from(extraction, artist["start"])
            if len(members) < 2 or any(members[0] is g[1] for g in groups if len(g) > 1):
                continue
            after = text[members[-1]["end"] : members[-1]["end"] + 70]
            if re.match(
                rf"^\s*(?:đã\s+)?(?:cùng nhau\s+|cùng\s+)?{PERFORMANCE_VERB}\b", after, re.I
            ) and not re.match(
                r"^\s*(?:đã\s+)?(?:cùng\s+)?(?:kết hợp|hợp tác|phát hành|ra mắt|sáng tác)", after, re.I
            ):
                groups.append(members)
        # "tiết mục/ca khúc X do A và B thể hiện"; "X do A thể hiện cùng B"
        for match in re.finditer(r"\bdo\s+", text):
            members = self._list_from(extraction, match.end())
            if not members:
                continue
            after = text[members[-1]["end"] : members[-1]["end"] + 60]
            if len(members) >= 2 and re.match(rf"^\s*(?:cùng\s+)?{PERFORMANCE_VERB}", after, re.I):
                groups.append(members)
            elif len(members) == 1:
                extra = re.match(
                    rf"^\s*{PERFORMANCE_VERB}\s+(?:cùng(?:\s+với)?|với)\s+(?:(?:nữ|nam)\s+)?(?:ca sĩ\s+|rapper\s+)?",
                    after,
                    re.I,
                )
                if extra:
                    partners = self._list_from(extraction, members[-1]["end"] + extra.end())
                    if partners:
                        groups.append([*members, *partners])
        for match in JOINT_TOGETHER.finditer(text):
            lo, _ = self._clause_bounds(text, match.start(), match.start())
            prior = [a for a in artists if a["end"] <= match.start()][-2:]
            sentence_start = max([m.end() for m in re.finditer(r"[.!?]\s", text[: match.start()])] or [0])
            subject = self._subject(extraction, window, match.start())
            candidates = [a for a in prior if a["start"] >= sentence_start - 200]
            if subject and candidates:
                groups.append([subject, candidates[-1]])
            del lo
        for group in groups:
            members = [m for m in group if m is not None]
            for a, b in combinations(members, 2):
                relate("PERFORMED_WITH", a, b)

    # --------------------------------------------------------------- driver
    def extract(self, window, slm_entities=()):
        text = window["text"]
        extraction = Extraction(text)
        for start, end, kind in self.entities(text, slm_entities, window):
            extraction.mention(start, end, kind)
        self.link(extraction)
        return self.relations(extraction, window)

    def relations_for(self, window, oracle_row):
        extraction = Extraction(window["text"])
        ids = {}
        for item in json.loads(oracle_row["entities_json"]):
            ids[item["id"]] = extraction.mention(item["start"], item["end"], item["type"])
        for link in json.loads(oracle_row["links_json"]):
            if link["target"] not in {"UNRESOLVED", "NIL"}:
                extraction.links[ids[link["entity"]]] = link["target"]
        return self.relations(extraction, window)
