from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

from pdis.attachment_archive import AttachmentContext, archive_pdf
from pdis.housing.pdf_notice import (
    application_windows, complex_above_table, grouped_rents, money_unit_above_table, parse_pdf, row_context,
)
from pdis.public_pdf import download_pdf
from pdis.storage.database import open_database


class PdfArchiveTests(TestCase):
    def test_pdf_keeps_a_separate_date_only_period_beside_a_timed_period(self):
        import pymupdf

        with pymupdf.open() as document:
            for text in ("2027. 1. 4. 10:00 ~ 1. 6. 17:00", "2027.1.8. ~ 2027.1.10.", "2027.1.4. ~ 2027.1.6."):
                page = document.new_page()
                for y in (60, 85, 110):
                    page.draw_line((45, y), (425, y))
                for x in (45, 160, 425):
                    page.draw_line((x, 60), (x, 110))
                page.insert_text((53, 76), "절차", fontname="korea", fontsize=10)
                page.insert_text((170, 76), "일정", fontname="korea", fontsize=10)
                page.insert_text((53, 101), "신청접수", fontname="korea", fontsize=10)
                page.insert_text((170, 101), text, fontname="helv", fontsize=10)
            windows = parse_pdf(document.tobytes())["application_windows"]
        self.assertEqual([(item["page"], item["start"], item["end"]) for item in windows],
                         [(1, "2027-01-04T10:00", "2027-01-06T17:00"), (2, "2027-01-08", "2027-01-10")])

    def test_date_only_application_rows_keep_the_stated_precision(self):
        def read(cell, label="신청접수"):
            return [(row["start"], row["end"]) for row in application_windows([["절차", "일정"], [label, cell]], 7, 1)]

        self.assertEqual(read("2027.1.4.\n~2027.1.28."), [("2027-01-04", "2027-01-28")])
        self.assertEqual(read("2026.11.19.\n~12.10."), [("2026-11-19", "2026-12-10")])
        for cell in ("2026.12.28.~1.4.", "2026.13.1.~2027.1.4.", "2027.1.4.", "2027.1.4.~2027.1.28. 예정", "접수 마감 후 1개월"):
            self.assertEqual(read(cell), [])
        self.assertEqual(read("2027.1.4.~2027.1.28.", "계약 체결"), [])

    def test_grouped_rent_table_uses_only_the_basic_terms(self):
        rows = [
            ["공급\n대상", "면적(㎡)", None, None, "임대조건(원)", None, None, None, "모집\n호수"],
            [None, "계", "전용", "공용", "보증금 최대 증액", None, "기본 임대조건", None, None],
            [None, None, None, None, "보증금", "월 임대료", "보증금", "월 임대료", None],
            ["10호", "39.40", "29.40", "10.00", "32,600,000", "338,000", "3,288,000", "499,000", "5"],
            [None, "38.82", "28.94", "9.88", "31,738,000", "329,100", "별도 안내", "485,400", "5"],
        ]
        areas, prices = grouped_rents(rows, 2, 1)
        self.assertEqual([(row["unit_type"], row["deposit_krw"], row["monthly_rent_krw"], row["audience"], row["row"])
                          for row in prices], [("전용 29.40㎡", 3_288_000, 499_000, "", 4)])
        self.assertEqual([row["area_sqm"] for row in areas], ["29.40"])
        for row, column, text in ((0, 4, "임대조건(천원)"), (1, 6, "전환 임대조건"), (2, 7, "관리비")):
            changed = [list(line) for line in rows]
            changed[row][column] = text
            self.assertEqual(grouped_rents(changed, 2, 1), ([], []))

    def test_distinct_versions_keep_two_originals_and_identical_bytes_reuse_one(self):
        sample = {"page_count": 3, "text_pages": 3, "areas": [], "rent_terms": [], "application_windows": []}
        context = AttachmentContext("lh", "행복주택 모집공고", "경기도", "부천시", date(2026, 12, 7), None)
        with TemporaryDirectory() as temporary:
            data = Path(temporary) / "data"
            with closing(open_database(data)) as database, patch(
                "pdis.attachment_archive.parse_pdf", return_value=sample,
            ) as parser:
                source = replace(context, origin_url="https://apply.lh.or.kr/notice", file_url="https://apply.lh.or.kr/a.pdf")
                original = archive_pdf(database, data, source, "모집공고.pdf", b"%PDF-original")
                repeat = archive_pdf(database, data, context, "다른파일명.pdf", b"%PDF-original")
                revised = archive_pdf(database, data, context, "모집공고.pdf", b"%PDF-amended")
                self.assertTrue(repeat["reused"])
                self.assertFalse(repeat["new_attachment"])
                self.assertEqual(original["original"], repeat["original"])
                self.assertNotEqual(original["original"], revised["original"])
                self.assertEqual(original["original"].read_bytes(), b"%PDF-original")
                self.assertEqual(json.loads(repeat["json"].read_text(encoding="utf-8"))["file_url"], source.file_url)
                self.assertEqual(parser.call_count, 2)
                self.assertIn(Path("공고문/경기도/부천시/2026/12"), original["folder"].relative_to(data).parents)
                self.assertEqual(len(list((original["folder"] / "01_원본").glob("*.pdf"))), 2)
                self.assertEqual(database.execute("SELECT count(*) FROM notice_attachment").fetchone()[0], 2)
                self.assertEqual(database.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_download_checks_both_hosts_and_returns_public_pdf(self):
        notice = "https://apply.gh.or.kr/public/notice"
        file_url = "https://apply-cdn.gh.or.kr/public/file?fileId=10"
        payloads = {
            "https://apply.gh.or.kr/robots.txt": b"User-agent: *\nAllow: /\n",
            "https://apply-cdn.gh.or.kr/robots.txt": b"User-agent: *\nAllow: /\n",
            notice: f'<a href="{file_url}">public.pdf (100 Byte)</a>'.encode(),
            file_url: b"%PDF-payload",
        }
        with patch("pdis.public_pdf.read_response", side_effect=lambda _, url, limit, **kw: (payloads[url], "utf-8")) as read:
            result = download_pdf(notice)
        self.assertEqual([call.args[1] for call in read.call_args_list], [
            "https://apply.gh.or.kr/robots.txt", notice, "https://apply-cdn.gh.or.kr/robots.txt", file_url,
        ])
        self.assertEqual((result.file_url, result.filename, result.content), (file_url, "public.pdf", b"%PDF-payload"))

    def test_download_does_not_request_a_disallowed_pdf_path(self):
        with patch(
            "pdis.public_pdf.read_response",
            return_value=(b"User-agent: *\nDisallow : /lhapply/lhFile.do\n", "utf-8"),
        ) as read:
            with self.assertRaisesRegex(ValueError, "자동 접근을 제한"):
                download_pdf("https://apply.lh.or.kr/lhapply/lhFile.do?fileid=1")
        self.assertEqual([call.args[1] for call in read.call_args_list], ["https://apply.lh.or.kr/robots.txt"])

    def test_detected_rows_preserve_currency_units_and_page_numbers(self):
        rows = [
            ["단지구분", "공급형", "공급대상", "주거전용", "임대보증금(천원)", "월임대료(원)", "최대전환시 임대조건"],
            ["안양냉천", "39", "대학생", "39.7926", "85,680", "371,280", "116,680"],
            [None, None, "청년", "39.7926", "90,720", "393,120", "123,720"],
        ]
        areas, rent = row_context(rows, 2, 3)
        self.assertEqual([record["area_sqm"] for record in areas], ["39.7926", "39.7926"])
        self.assertEqual([record["deposit_krw"] for record in rent], [85680000, 90720000])
        self.assertEqual(rent[1]["monthly_rent_krw"], 393120)
        self.assertEqual({record["page"] for record in areas + rent}, {2})
        windows = application_windows([
            ["청약 접수", None, "‘26.12.7.(월) 10:00 ~ ‘26.12.9.(수) 17:00"],
            ["서류 접수", None, "‘26.12.21.(월) 10:00 ~ ‘26.12.23.(수) 17:00"],
        ], 11, 1)
        self.assertEqual(len(windows), 1)
        self.assertEqual((windows[0]["start"], windows[0]["end"], windows[0]["page"]),
                         ("2026-12-07T10:00", "2026-12-09T17:00", 11))

    def test_lh_schedule_column_excludes_the_in_person_application_window(self):
        windows = application_windows([
            ["신청접수", "인터넷청약자"],
            [None, "서류제출 대상자발표"],
            ["- 인터넷(모바일)청약접수\n2026.12.21(월) 10:00\n~2026.12.23.(수) 16:00\n"
             "※인터넷 청약신청은 24시간 가능\n- 현장접수\n2026.12.23.(수)10:00 ~ 16:00",
             "2027.01.07.(목)\n14:00 이후"],
        ], 13, 1)
        self.assertEqual([(w["start"], w["end"], w["page"]) for w in windows],
                         [("2026-12-21T10:00", "2026-12-23T16:00", 13)])

    def test_same_year_application_range_with_merged_rows_ignores_other_milestones(self):
        period = "’26.03.09(월) 10시\n~ 03.11(수) 17시"
        rows = [
            ["인터넷 신청접수", "서류제출 대상자", "계약체결"],
            [f"{period}\n전자\n{period}\n현장", "’26.03.16(월) 17:00", "’26.06.09(화) 10:00 ~ 06.11(목) 17:00"],
        ]
        windows = application_windows(rows, 16, 1)
        self.assertEqual([(w["start"], w["end"], w["page"]) for w in windows],
                         [("2026-03-09T10:00", "2026-03-11T17:00", 16)])
        rows[1][0] += "\n’26.03.12(목) 10시 ~ 03.13(금) 17시"
        self.assertEqual(application_windows(rows, 16, 1), [])

    def test_stacked_basic_rents_use_the_table_unit_and_match_audiences(self):
        rows = [
            ["공급 형별", "기본임대조건", None, None, None, None, "최대전환 시 임대조건", None],
            [None, "신분 요건", "임대보증금", None, None, "월임대료", "임대보증금", "월임대료"],
            [None, None, "계", "계약금", "잔금", None, None, None],
            ["22A", "소득無\n청년\n소득有\n신혼부부\n/장기종사자",
             "1,000 100 900\n2,000 200 1,800\n3,000 300 2,700", None, None,
             "10\n20\n30", "7,000\n8,000\n9,000", "70\n80\n90"],
        ]
        unit = money_unit_above_table([(510, 64, 590, 72, "(단위 : 천원)")], 80)
        _, rents = row_context(rows, 3, 1, table_money_scale=unit)
        self.assertEqual([(row["audience"], row["deposit_krw"], row["monthly_rent_krw"]) for row in rents], [
            ("청년(소득無)", 1000000, 10000), ("청년(소득有)", 2000000, 20000),
            ("신혼부부/장기종사자", 3000000, 30000),
        ])
        self.assertEqual(row_context(rows, 3, 1)[1], [])
        rows[3][2] = rows[3][2].replace("1,800", "1,801")
        self.assertEqual(row_context(rows, 3, 1, table_money_scale=unit)[1], [])

    def test_nearest_complex_heading_is_used_for_a_table_without_complex_column(self):
        blocks = [
            (43, 57.29, 548, 68.33, "■ 부천상동 행복주택 : 경기도 부천시 원미구 부일로 232"),
            (43, 401.21, 548, 412.25, "■ 부천도당 행복주택 : 경기도 부천시 원미구 삼작로 292번길 41-9"),
        ]
        self.assertEqual(complex_above_table(blocks, 416.99), "부천도당 행복주택")
        self.assertEqual(complex_above_table(blocks, 73.47), "부천상동 행복주택")
        self.assertEqual(complex_above_table(blocks, 568.27), "")
