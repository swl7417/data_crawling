import io
import json
import unittest
from contextlib import closing, redirect_stdout
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.attachment_archive import AttachmentContext, archive_pdf
from pdis.batch import main
from pdis.pdf_inbox import NoticeCandidate, match_notice, notice_catalog, process_inbox, title_cities, title_key
from pdis.storage.database import KST, open_database

TITLE = "20261207_부천시 행복주택 예비입주자 모집공고"
FILENAME = "붙임_부천시행복주택예비자모집공고(20261207).pdf"
LH_ID = "03:2015122300021172"
ORIGIN = "https://apply.lh.or.kr/a?panId=2015122300021172&ccrCnntSysDsCd=03"
PAGE = "부천시 행복주택 예비입주자 모집\n(입주자모집공고일  : 2026. 12. 07.)"
RESULT = {"page_count": 3, "text_pages": 3, "areas": [], "rent_terms": [], "application_windows": []}


def add_notice(database, source, external_id, fields):
    with database:
        database.execute("INSERT OR IGNORE INTO source VALUES (?, ?, ?)", (source, source, ORIGIN))
        cursor = database.execute(
            "INSERT INTO notice (source_code,external_id,first_seen_at,last_seen_at) VALUES (?, ?, 'now', 'now')",
            (source, external_id),
        )
        database.execute(
            """
            INSERT INTO notice_version (notice_id,unit_id,version_number,content_sha256,content_json)
            VALUES (?, '', 1, 'fixture', ?)
            """,
            (cursor.lastrowid, json.dumps(fields, ensure_ascii=False)),
        )
    return cursor.lastrowid


class PdfInboxTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data"
        self.inbox = self.data / "inbox"
        self.inbox.mkdir(parents=True)

    def test_scan_candidates_stay_pending_and_do_not_update_a_matching_notice(self):
        config = self.root / "config"
        config.mkdir()
        (config / "collection.ini").write_text("[collection]\nsources=lh\nregions=경기\n", encoding="utf-8")
        original = self.inbox / FILENAME
        original.write_bytes(b"%PDF-scan")
        with closing(open_database(self.data)) as database:
            add_notice(database, "lh", LH_ID, {"title": TITLE, "announced_date": "2026-12-07", "region": "경기도", "url": ORIGIN})
        pages = [{"pdf_page": 2, "lines": [{"text": "월임대료 987,654원 · 접수 마감 2026-12-30"}]}]
        output = io.StringIO()
        with patch("pdis.pdf_inbox.first_page_text", return_value=""), patch(
            "pdis.pdf_inbox.scan_review", return_value=(self.data / "ocr_pending" / "scan.json", pages),
        ), patch("pdis.batch.datetime") as clock, patch("pdis.batch.sys.stdin", io.StringIO()), patch(
            "builtins.input", side_effect=AssertionError("OCR stays pending"),
        ), redirect_stdout(output):
            clock.now.return_value = datetime(2026, 12, 17, tzinfo=KST)
            self.assertEqual(main(self.root, ["--inbox"]), 2)
            self.assertEqual(main(self.root, ["--report"]), 0)

        self.assertIn("확인 대기", output.getvalue())
        self.assertIn("원문 2쪽", output.getvalue())
        self.assertIn("#page=2", output.getvalue())
        self.assertIn("987,654", output.getvalue())
        self.assertEqual(original.read_bytes(), b"%PDF-scan")
        report = json.loads((self.data / "reports" / "2026-12-17_공고요약.json").read_bytes())
        notice, = report["notices"]
        self.assertEqual(notice["application"]["state"], "unconfirmed")
        self.assertEqual(notice["rent_state"], "unconfirmed")
        self.assertEqual(notice["current_pdfs"], [])
        with closing(open_database(self.data)) as database:
            self.assertEqual(database.execute("SELECT count(*) FROM notice_attachment").fetchone()[0], 0)

    def test_scan_approval_publishes_only_selected_values_with_their_pages(self):
        config = self.root / "config"
        config.mkdir()
        (config / "collection.ini").write_text("[collection]\nsources=lh\nregions=경기\n", encoding="utf-8")
        original = self.inbox / FILENAME
        original.write_bytes(b"%PDF-review")
        with closing(open_database(self.data)) as database:
            add_notice(database, "lh", LH_ID, {"title": TITLE, "announced_date": "2026-12-07",
                                               "region": "경기도", "url": ORIGIN})
        pages = [{"pdf_page": 1, "lines": [{"text": "접수 마감 2026-12-30"}]},
                 {"pdf_page": 2, "lines": [{"text": "보증금 100,000원 월임대료 987,654원"}]}]
        approved = io.StringIO("y\n2026-12-30 18:00\n3\n1\n26A\nA단지\n\n100,000\n2\n\ny\n")
        cancelled = io.StringIO(approved.getvalue()[:-2] + "n\n")
        with patch("pdis.pdf_inbox.first_page_text", return_value=""), patch(
            "pdis.pdf_inbox.scan_review", return_value=(self.data / "ocr_pending" / "scan.json", pages),
        ), patch("pdis.attachment_archive.parse_pdf", return_value={**RESULT, "page_count": 2, "text_pages": 0}), patch(
            "pdis.batch.datetime",
        ) as clock, redirect_stdout(io.StringIO()) as output:
            clock.now.return_value = datetime(2026, 12, 17, tzinfo=KST)
            with patch("pdis.batch.sys.stdin", cancelled), patch.object(cancelled, "isatty", return_value=True):
                self.assertEqual(main(self.root, ["--inbox"]), 2)
            self.assertFalse((self.data / "ocr_approved").exists())
            with patch("pdis.batch.sys.stdin", approved), patch.object(approved, "isatty", return_value=True):
                self.assertEqual(main(self.root, ["--inbox"]), 0)
            with patch("pdis.batch.sys.stdin", io.StringIO()), patch(
                "builtins.input", side_effect=AssertionError("replay must not ask"),
            ):
                self.assertEqual(main(self.root, ["--inbox"]), 0)
            self.assertEqual(main(self.root, ["--report"]), 0)

        self.assertIn("원문에 있는 PDF 쪽 번호", output.getvalue())
        report = json.loads((self.data / "reports" / "2026-12-17_공고요약.json").read_bytes())
        notice, = report["notices"]
        self.assertEqual(notice["application"]["deadline"], "2026-12-30T18:00")
        deadline_evidence, = notice["application"]["evidence"]
        self.assertEqual((deadline_evidence["kind"], deadline_evidence["official_url"], deadline_evidence["pdf_page"]),
                         ("reviewed_ocr", ORIGIN, 1))
        rent, = notice["rent_terms"]
        self.assertEqual(rent["complex"], "A단지")
        self.assertEqual(rent["deposit_krw"], 100000)
        self.assertEqual(rent["amounts"]["deposit_krw"]["evidence"]["pdf_page"], 2)
        self.assertIsNone(rent["monthly_rent_krw"])
        self.assertEqual(rent["amounts"]["monthly_rent_krw"], {"state": "unconfirmed", "evidence": None})
        self.assertEqual(rent["audience_state"], "unconfirmed")
        self.assertNotIn("987654", json.dumps(report))
        with closing(open_database(self.data)) as database:
            self.assertEqual(database.execute("SELECT count(*) FROM notice_attachment").fetchone()[0], 1)
            result, = database.execute("SELECT result_json FROM pdf_extraction").fetchone()
            self.assertEqual(json.loads(result)["rent_terms"], [])

    def test_inbox_terminal_registers_pending_file_and_reuses_it_on_retry(self):
        config = self.root / "config"
        config.mkdir()
        (config / "collection.ini").write_text("[collection]\nsources=lh\nregions=경기\n", encoding="utf-8")
        sample = self.inbox / FILENAME
        sample.write_bytes(b"%PDF-standalone")
        title = "부천시 행복주택 (입주자/예비자 모집)"
        stdin = io.StringIO(f"y\n{title}\nLH\n경기도\n부천시\n\n{ORIGIN}\n")
        stream = io.StringIO()
        with patch("pdis.batch.sys.stdin", stdin), patch.object(stdin, "isatty", return_value=True), patch(
            "pdis.pdf_inbox.first_page_text", return_value=PAGE,
        ) as first_page, patch("pdis.attachment_archive.parse_pdf", return_value=RESULT) as parser, redirect_stdout(stream):
            self.assertEqual(main(self.root, ["--inbox"]), 0)
            sample.rename(sample.with_name("같은 문서의 다른 파일명.pdf"))
            self.assertEqual(main(self.root, ["--inbox"]), 0)
            summary, = self.data.rglob("검토요약-*.md")
            summary.unlink()
            self.assertEqual(main(self.root, ["--inbox"]), 0)
        self.assertEqual(first_page.call_count, 1)
        self.assertEqual(parser.call_count, 1)
        self.assertEqual(stream.getvalue().count("독립 공고문으로 등록할까요"), 1)
        self.assertIn("이미 보관", stream.getvalue())
        self.assertIn(title, summary.read_text(encoding="utf-8"))
        self.assertEqual(len(list(self.data.glob("공고문/**/01_원본/*.pdf"))), 1)
        with closing(open_database(self.data)) as database:
            stored, = database.execute("SELECT notice_id, origin_url, context_json FROM notice_attachment")
            self.assertIsNone(stored["notice_id"])
            self.assertEqual(stored["origin_url"], ORIGIN)
            self.assertEqual(json.loads(stored["context_json"])["posted"], "2026-12-07")
            self.assertEqual(database.execute("SELECT count(*) FROM pdf_extraction").fetchone()[0], 1)

    def test_inbox_recognizes_standalone_archived_before_context_was_stored(self):
        sample = self.inbox / FILENAME
        raw = b"%PDF-standalone"
        sample.write_bytes(raw)
        context = AttachmentContext("lh", TITLE, "경기도", "부천시", date(2026, 12, 7), ORIGIN)
        with closing(open_database(self.data)) as database, patch("pdis.attachment_archive.parse_pdf", return_value=RESULT):
            result = archive_pdf(database, self.data, context, FILENAME, raw)
            with database:
                database.execute("UPDATE notice_attachment SET context_json = NULL")
            with patch("builtins.input", side_effect=AssertionError("already archived")), redirect_stdout(io.StringIO()):
                self.assertEqual(process_inbox(database, self.data, self.inbox, (), interactive=True), 0)
                result["summary"].unlink()
                self.assertEqual(process_inbox(database, self.data, self.inbox, (), interactive=True), 0)
            self.assertTrue(result["summary"].is_file())
            self.assertEqual(database.execute("SELECT count(*) FROM notice_attachment").fetchone()[0], 1)

    def test_filename_and_pdf_heading_match_the_same_lh_notice_through_myhome(self):
        fields = {"title": TITLE, "announced_date": "2026-12-07", "region": "경기도", "url": ORIGIN}
        with closing(open_database(self.data)) as database:
            add_notice(database, "lh", LH_ID, fields)
            add_notice(database, "myhome", "21648", {**fields, "publisher_url": ORIGIN, "district": "부천시 오정구"})
            catalog = notice_catalog(database)
        by_filename, cities, reason = match_notice(catalog, FILENAME, "")
        by_heading, _, _ = match_notice(catalog, "download.pdf", PAGE)
        self.assertEqual((by_filename.source, by_filename.external_id, cities, reason), ("lh", LH_ID, {"부천시"}, ""))
        self.assertEqual(by_heading, by_filename)

    def test_same_title_from_unrelated_sources_remains_pending(self):
        fields = {"title": TITLE, "announced_date": "2026-12-07"}
        catalog = {title_key(TITLE): [NoticeCandidate("lh", LH_ID, fields), NoticeCandidate("ih", "notice:1", fields)]}
        match, _, _ = match_notice(catalog, FILENAME, PAGE)
        self.assertIsNone(match)
        wrong_date = PAGE.replace("2026. 12. 07.", "2026. 12. 08.")
        match, _, reason = match_notice({title_key(TITLE): [NoticeCandidate("lh", LH_ID, fields)]}, FILENAME, wrong_date)
        self.assertIsNone(match)
        self.assertIn("게시일", reason)

    def test_city_comes_from_the_title_and_stored_districts_of_the_same_region(self):
        def candidate(title, region, district=""):
            return NoticeCandidate("lh", title, {"title": title, "region": region, "district": district})

        notices = [candidate("a", "경기도", "하남시"), candidate("b", "서울특별시", "강남구"), candidate("c", "경기도", "경기도")]
        catalog = {item.external_id: [item] for item in notices}
        self.assertEqual(title_cities(catalog, candidate("하남시 장기전세", "경기도"), ()), {"하남시"})
        self.assertEqual(title_cities(catalog, candidate("강남구 매입임대", "경기도"), ()), set())
        self.assertEqual(title_cities(catalog, candidate("부천시 행복주택", "경기도"), ("서울", "경기", "부천시")), {"부천시"})

    def test_inbox_keeps_unmatched_files_and_reuses_the_completed_attachment(self):
        matching = self.inbox / FILENAME
        missing = self.inbox / "미등록 공고(20261207).pdf"
        matching.write_bytes(b"%PDF-matching")
        missing.write_bytes(b"%PDF-missing")
        stream = io.StringIO()
        fields = {"title": TITLE, "announced_date": "2026-12-07", "region": "경기도", "url": ORIGIN}
        with closing(open_database(self.data)) as database:
            notice_id = add_notice(database, "lh", LH_ID, fields)
            with patch(
                "pdis.pdf_inbox.first_page_text", side_effect=lambda raw: PAGE if raw == matching.read_bytes() else "",
            ), patch("pdis.attachment_archive.parse_pdf", return_value=RESULT) as parser, redirect_stdout(stream):
                self.assertEqual(process_inbox(database, self.data, self.inbox, ("부천시",)), 2)
                self.assertEqual(process_inbox(database, self.data, self.inbox, ("부천시",)), 2)
            self.assertEqual(parser.call_count, 1)
            self.assertEqual(database.execute("SELECT notice_id FROM notice_attachment").fetchall()[0][0], notice_id)
            self.assertEqual(database.execute("SELECT count(*) FROM notice_attachment").fetchone()[0], 1)
        self.assertTrue(missing.exists())
        self.assertIn("보관 완료", stream.getvalue())
        self.assertIn("이미 보관", stream.getvalue())
        self.assertIn("확인 대기", stream.getvalue())

    def test_script_runs_inbox_after_collection_and_skips_network_in_inbox_mode(self):
        config = self.root / "config"
        config.mkdir()
        (config / "collection.ini").write_text("[collection]\nsources=lh\nregions=경기\n", encoding="utf-8")
        steps = []
        with patch("pdis.batch.collect", side_effect=lambda *_: steps.append("api") or 0), patch(
            "pdis.batch.process_inbox", side_effect=lambda *_, **__: steps.append("inbox") or 0,
        ), redirect_stdout(io.StringIO()):
            (self.inbox / FILENAME).write_bytes(b"%PDF-fixture")
            self.assertEqual(main(self.root, []), 0)
            self.assertEqual(steps, ["api", "inbox"])
            steps.clear()
            self.assertEqual(main(self.root, ["--inbox"]), 0)
            self.assertEqual(steps, ["inbox"])
