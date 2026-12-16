import unittest

from scripts.competition_rosters import parse


class CompetitionRosterTests(unittest.TestCase):
    def test_masked_singer_keeps_revealed_contestants_only(self):
        page = {
            "title": "Ca sĩ mặt nạ (mùa 2)",
            "text": """<table>
        <tr><th colspan="2">Tên nhân vật</th><th>Tên nghệ sĩ</th></tr>
        <tr><th>1</th></tr><tr><th>Vòng 1</th></tr>
        <tr><td>A</td><td>Hoa</td><td><a title="Ca sĩ A" href="/wiki/A">A</a></td></tr>
        <tr><td>B</td><td>Mưa</td><td>TBA</td></tr></table>""",
        }
        series, season, entries = parse(page)
        self.assertEqual((series, season), ("Ca sĩ mặt nạ", 2))
        self.assertEqual([(r["name"], r["fields"]) for r in entries], [("A", ["Mascot · Hoa"])])

    def test_blind_audition_hometown_is_not_artist_page(self):
        page = {
            "title": "Giọng hát Việt (mùa 1)",
            "text": """<table><tr><th>Top 1 Thí sinh</th></tr></table>
            <table><tr><th>STT</th><th>Thí sinh</th><th>Bài hát</th><th>Lựa chọn</th></tr>
            <tr><td>1</td><td>Người A (<a href="/wiki/B" title="Tỉnh B">Tỉnh B</a>)</td>
            <td>Bài A</td><td>0</td></tr>
            <tr><td>2</td><td><a href="/wiki/C" title="Ca sĩ C">Người C</a> (Tỉnh D)</td>
            <td>Bài C</td><td>0</td></tr></table>""",
        }
        rows = parse(page)[2]
        self.assertEqual([(r["name"], r["article"]) for r in rows], [("Người A", ""), ("Người C", "Ca sĩ C")])
