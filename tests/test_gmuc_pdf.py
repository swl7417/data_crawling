import io
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from pdis.batch import main
from pdis.storage.database import open_database

POST = "https://www.mss.go.kr/site/gyeonggi/ex/bbs/View.do?bcIdx=123&cbIdx=323"
PDF = "https://www.mss.go.kr/common/board/Download.do?bcIdx=123&cbIdx=323&streFileNm=sample.pdf"
ROBOTS = "https://www.mss.go.kr/robots.txt"
LISTING = """
<input name="regSdt" value="20260301"><input name="regEdt" value="20260331">
<input name="searchKey" value="광명">
전체 : <b>1</b>건 현재 페이지 : <b>1</b>/1
<tr title="광명 행복주택 확인서 안내" onclick="doBbsFView('323','123','16010100','123');"></tr>
"""
DETAIL = """
<span class="name">[광명도시공사] 광명 행복주택 입주자모집공고문.pdf <em>[100 KB]</em></span>
<a href="https://house.gmuc.co.kr/other.pdf">외부 링크</a>
<a href="/common/board/Download.do?bcIdx=123&amp;cbIdx=323&amp;streFileNm=sample.pdf">내려받기</a>
"""
PAGE = "광명 행복주택 입주자 모집\n(입주자모집공고일 : 2025.12.30.)"
RESULT = {"page_count": 1, "text_pages": 1, "areas": [], "rent_terms": [], "application_windows": []}


class GmucPdfTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "collection.ini"
        self.config.write_text(
            "[collection]\nsources=gmuc\nregions=경기\n"
            "[period]\nmode=fixed\nstart_date=2026-03-01\nend_date=2026-03-31\n",
            encoding="utf-8",
        )
        self.args = ["--config", str(self.config)]

    def response(self, _, address, limit, *, follow_robots_redirect=False, rules="Allow: /", listing=LISTING):
        if address == ROBOTS:
            return f"User-agent: *\n{rules}\n".encode(), "utf-8"
        if address == POST:
            return DETAIL.encode(), "utf-8"
        if address == PDF:
            return b"%PDF-fixture", "utf-8"
        url = urlsplit(address)
        self.assertEqual(url.path, "/site/gyeonggi/ex/bbs/List.do")
        self.assertEqual(parse_qs(url.query), {
            "cbIdx": ["323"], "tgtTypeCd": ["SUB_CONT"], "searchKey": ["광명"],
            "regSdt": ["20260301"], "regEdt": ["20260331"], "pageIndex": ["1"],
        })
        return listing.encode(), "utf-8"

    def test_normal_entry_point_fetches_registered_repost_and_reuses_the_pdf(self):
        with patch("pdis.public_pdf.read_response", side_effect=self.response) as http, patch(
            "pdis.gmuc_pdf.first_page_text", return_value=PAGE,
        ), patch("pdis.attachment_archive.parse_pdf", return_value=RESULT) as parse, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(self.root, self.args + ["--dry-run"]), 0)
            self.assertEqual(http.call_count, 0)
            self.assertEqual(main(self.root, self.args), 0)
            self.assertEqual(main(self.root, self.args), 0)
        self.assertEqual(parse.call_count, 1)
        self.assertEqual([call.args[1] for call in http.call_args_list if "List.do" not in call.args[1]],
                         [ROBOTS, POST, PDF, ROBOTS, POST, PDF])
        self.assertIn("기존 보관본 재사용", out.getvalue())
        with closing(open_database(self.root / "data")) as db:
            attachment, = db.execute("SELECT origin_url, file_url, archive_folder FROM notice_attachment")
            self.assertEqual((attachment["origin_url"], attachment["file_url"]), (POST, PDF))
            self.assertIn("2025-12-30_GMUC", attachment["archive_folder"])
            self.assertEqual(db.execute("SELECT count(*) FROM raw_artifact").fetchone()[0], 1)

    def test_robots_denial_and_unexpected_listing_are_distinct_from_confirmed_zero(self):
        responses = (
            ({"rules": "Disallow: /common/board/"}, 2, "부분 수집"),
            ({"listing": "<html>Unavailable</html>"}, 2, "조회 실패"),
            ({"listing": LISTING.split("<tr")[0].replace("전체 : <b>1", "전체 : <b>0")}, 0, "정상 0건"),
        )
        for options, code, message in responses:
            with self.subTest(message=message), patch(
                "pdis.public_pdf.read_response", side_effect=lambda *args, **kwargs: self.response(
                    *args, **kwargs, **options,
                ),
            ) as http, redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(self.root, self.args), code)
                self.assertIn(message, out.getvalue())
                self.assertNotIn(PDF, [call.args[1] for call in http.call_args_list])
