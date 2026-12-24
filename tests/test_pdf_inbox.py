import io
import json
import unittest
from contextlib import closing, redirect_stdout
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.attachment_archive import AttachmentContext, archive_pdf
from pdis.batch import main
from pdis.pdf_inbox import NoticeCandidate, match_notice, notice_catalog, process_inbox, title_key
from pdis.storage.database import open_database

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
