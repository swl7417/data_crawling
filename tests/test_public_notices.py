import io
import json
import unittest
from contextlib import closing, redirect_stdout
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.batch import main
from pdis.housing.notice_identity import notice_key
from pdis.public_notices import BOARDS, collect_board, collect_gh_attachment, replay_board
from pdis.storage.database import get_run, open_database

GH, _, SH = BOARDS
GH_DETAIL = "https://apply.gh.or.kr/sb/sr/sr7150/selectPbancDetailView.do?pbancKndCd=01&pbancNo=123"
SH_DETAIL = "https://www.i-sh.co.kr/main/lay2/program/S1T294C295/www/brd/m_241/view.do?seq=456"
SH_VIEW = "https://housing.seoul.go.kr/site/main/sh/publicLease/view?seq=1&cp=1&supplyType=publicLease"
GH_FILE = "https://apply-cdn.gh.or.kr/sr/sr7150/selectFileDown.do?pbancNo=123&atchFileSn=1"
GH_COPY = "https://apply-cdn.gh.or.kr/sr/sr7150/selectFileDown.do?pbancNo=123&atchFileSn=2"
GH_PAGE = """
총게시물 : <b>2</b>&nbsp; 페이지 : <b>1</b>/1
<table>
<tr><td>1</td><td>행복주택</td><td><a data-pbancNo="123" data-pbancKndCd="01">부천 행복주택 입주자 모집</a></td>
<td>부천시<td><img alt="pdf"><td>2026-12-10<td>2026-12-22<td>접수중</tr>
<tr><td>2</td><td>공공임대</td><td><a data-pbancNo="999" data-pbancKndCd="01">잔여세대 일반매각 공고</a></td>
<td>부천시<td><td>2026-12-09<td>2026-12-16</tr>
</table>
""".encode()


def sh_page(posted, title, link=SH_DETAIL):
    return f"""
    <table><tr><td>1</td><td>영구임대주택</td>
    <td><!-- <a href="/site/main/sh/publicLease/view?seq=1&cp=1&amp;supplyType=publicLease"></a>-->{title}</td><td>{posted}</td>
    <td>2027-03-25</td><td>모집중</td><td>공급부서</td><td><a href="{link}">바로가기</a></td></tr></table>
    """.encode()


class PublicNoticeTests(unittest.TestCase):
    def test_default_entry_point_archives_web_notices_and_replays_list_pages(self):
        older = SH_DETAIL.replace("456", "321")
        requests = {
            GH.page_url(1): GH_PAGE,
            BOARDS[1].page_url(1): GH_PAGE.replace(b"2026-12-10", b"2026-10-10").replace(b"2026-12-09", b"2026-10-09"),
            SH.page_url(1): sh_page("2026-12-11", "영구임대주택 예비입주자 모집"),
            SH_VIEW: ("<p>제목</p><h3>영구임대주택 예비입주자 모집</h3><p>공고일</p><p>2026-12-11</p>"
                      "<p>상세 정보</p><p>■ 접수기간 : 2026. 12. 14.(월) ~ 12. 18.(금)</p>").encode(),
            SH.page_url(2): sh_page("2026-10-30", "이전 모집 공고", older),
            GH_DETAIL: f'<a href="{GH_FILE}">입주자 모집공고문.pdf</a>'.encode(),
            GH_FILE: b"%PDF-example",
        }
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / "data"
            conf = root / "config"
            conf.mkdir()
            (conf / "collection.ini").write_text(
                "[collection]\nsources=gh,sh_portal\nregions=경기,서울\n"
                "[period]\nmode=fixed\nstart_date=2026-11-02\nend_date=2026-12-16\n", encoding="utf-8",
            )
            with patch("pdis.public_pdf.PublicWebSession.fetch", side_effect=lambda url, _: (requests[url], "utf-8")) as fetch, patch(
                "pdis.attachment_archive.parse_pdf",
                return_value={"page_count": 1, "text_pages": 1, "areas": [], "rent_terms": [], "application_windows": []},
            ), redirect_stdout(io.StringIO()):
                self.assertEqual(main(root, []), 0)
                self.assertEqual(main(root, []), 0)
            # The SH original is stored as a reference link.
            self.assertNotIn(SH_DETAIL, [call.args[0] for call in fetch.call_args_list])
            self.assertEqual([call.args[0] for call in fetch.call_args_list].count(GH_FILE), 1)
            with closing(open_database(data)) as database:
                self.assertEqual(database.execute("SELECT count(*) FROM notice").fetchone()[0], 2)
                self.assertEqual(database.execute("SELECT count(*) FROM notice_version").fetchone()[0], 2)
                self.assertEqual(database.execute("SELECT count(*) FROM notice_attachment").fetchone()[0], 1)
                self.assertIsNone(database.execute("""
                    SELECT json_extract(v.content_json, '$.application_end_date')
                    FROM notice_version v JOIN notice n ON n.id=v.notice_id WHERE n.source_code='sh_portal'
                """).fetchone()[0])
                self.assertEqual(replay_board(database, data, get_run(database, 3))["normalized_records"], 2)
            summary, = (data / "reports").glob("*.json")
            application = next(row for row in json.loads(summary.read_bytes())["notices"] if row["source"] == "sh_portal")["application"]
            self.assertEqual((application["start"], application["deadline"]), ("2026-12-14", "2026-12-18"))
            self.assertEqual(application["evidence"][0]["official_url"], SH_VIEW)
        self.assertEqual(notice_key("myhome", "x", {"publisher_url": GH_DETAIL}), ("gh", "7150:01:123"))
        self.assertEqual(notice_key("myhome", "y", {"publisher_url": SH_DETAIL}), ("sh_portal", "456"))

    def test_same_named_gh_pdfs_require_matching_bytes(self):
        detail = (
            f'<a href="{GH_FILE}">행복주택 입주자 모집공고문.pdf</a>'
            f'<a href="{GH_COPY}">행복주택 입주자 모집공고문.pdf</a>'
        ).encode()
        requests = {GH.page_url(1): GH_PAGE, GH_DETAIL: detail, GH_FILE: b"%PDF-version-one", GH_COPY: b"%PDF-version-two"}
        with TemporaryDirectory() as folder, closing(open_database(Path(folder))) as database:
            data = Path(folder)
            with patch("pdis.public_pdf.PublicWebSession.fetch", side_effect=lambda url, _: (requests[url], "utf-8")):
                from pdis.public_pdf import PublicWebSession
                session = PublicWebSession()
                run, records = collect_board(database, data, GH, date(2026, 12, 1), date(2026, 12, 16), 2, session)
                self.assertEqual(run["status"], "success")
                self.assertEqual(collect_gh_attachment(database, data, records[0], session), "확인 대기")
            self.assertEqual(database.execute("SELECT count(*) FROM notice_attachment").fetchone()[0], 0)
