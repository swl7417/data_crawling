import io
import json
import sys
import unittest
from contextlib import closing, redirect_stdout
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.batch import main
from pdis.pdf_report import collection_state, previous_summary, print_pdf, report_html
from pdis.storage.database import KST, open_database

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from daily_report import run  # noqa: E402

NOW = datetime(2026, 12, 30, 7, 30, tzinfo=KST)
COLLECTED = "2026-12-29T22:20:00.000000+00:00"


def notice(number, deadline=None, status="접수 중", **fields):
    application = {"start": None, "deadline": deadline, "scope": "reported_application", "schedule_conflict": False, **fields.pop("application", {})}
    return {"section": "경기", "cities": ["광명시"], "title": f"공고 {number}", "source": "lh", "external_id": str(number),
            "posted_date": "2026-12-20", "official_url": f"https://example.org/{number}", "application_status": status,
            "application": application, "rent_state": "unconfirmed", "rent_terms": [], **fields}


def summary(day, *notices):
    return {"schema_version": 1, "date": day, "notices": list(notices)}


def term(deposit, rent, page=None):
    return {"deposit_krw": deposit, "monthly_rent_krw": rent, "evidence": {"pdf_page": page}}


class PdfReportTests(unittest.TestCase):
    def test_groups_notices_and_never_states_unconfirmed_values(self):
        payload = summary(
            "2026-12-30",
            notice(1, "2026-12-30", rent_terms=[term(26_856_000, 111_900, 3), term(48_000_000, None, 2)]),
            notice(2, "2027-01-06T17:00"), notice(3, "2027-01-07", application={"start": "2027-01-02"}),
            notice(4), notice(5, "2027-01-03", application={"schedule_conflict": True}),
            notice(6, "2026-12-29", "마감"), notice(7, "2027-01-20", "취소"),
            notice(8, rent_state="deferred", title="<b>주의</b>", official_url="javascript:alert(1)"),
        )
        page = report_html(payload, None, COLLECTED, [], NOW)
        soon, later, unclear = page.split("<h2>")[1:]
        self.assertTrue(soon.startswith("7일 안에 마감 (2건)") and "공고 1" in soon and "1월 6일 17:00" in soon)
        self.assertIn("보증금 2,685.6~4,800만원<br>월세 111,900원", soon)
        self.assertIn("공고문 PDF 2, 3쪽", soon)
        self.assertTrue(later.startswith("접수 중이거나 예정 (1건)") and "1월 2일 접수 시작" in later)
        self.assertTrue(unclear.startswith("일정 확인이 필요한 공고 (3건)") and "계약 시 안내" in unclear)
        self.assertNotIn("1월 3일", unclear)
        self.assertNotIn("공고 6", page)
        self.assertNotIn("공고 7", page)
        self.assertIn("&lt;b&gt;주의&lt;/b&gt;", page)
        self.assertNotIn("javascript:", page)
        self.assertNotIn("reported_application", page)
        self.assertNotIn('class="warn"', page)
        self.assertNotIn("새로 확인</span>", page)

    def test_shows_who_may_apply_and_how(self):
        supply = {"audience": "청년", "application": {"channel": "온라인"},
                  "eligibility": {"requirements": [{"text": "미혼 <청년>."}, {"text": "창업자."}]}}
        payload = summary(
            "2026-12-30", notice(1, "2027-01-04", notice_details={
                "eligibility": ["가" * 161], "supply": "4세대", "channels": ["등기우편"], "channel_notes": ["소인 분까지 유효"]}),
            notice(2, "2027-01-20", supply_types=[supply]), notice(3, supply_types=[supply, {**supply, "audience": "고령자"}]),
            notice(4, "2027-01-20"))
        page = report_html(payload, None, COLLECTED, [], NOW)
        soon, later, unclear = page.split("<h2>")[1:]
        self.assertIn("가" * 160 + "… (이하 공고 확인)", soon)
        self.assertIn("<b>공급</b> 4세대", soon)
        self.assertIn("<b>접수 방법</b> 등기우편</small><small>소인 분까지 유효", soon)
        self.assertIn("미혼 &lt;청년&gt;. 창업자.", later)
        self.assertEqual(later.count("<b>신청 자격</b>"), 1)
        self.assertIn("<b>신청 자격</b> 청년, 고령자", unclear)

    def test_marks_new_and_changed_notices_against_the_previous_day(self):
        with TemporaryDirectory() as folder:
            for day in ("2026-12-20", "2026-12-29", "2026-12-30"):
                Path(folder, f"{day}_공고요약.json").write_text(
                    json.dumps(summary(day, notice(1, "2027-01-05"), notice(2, "2027-01-05"))), encoding="utf-8")
            before = previous_summary(Path(folder), "2026-12-30")
            self.assertIsNone(previous_summary(Path(folder), "2026-12-20"))
        self.assertEqual(before["date"], "2026-12-29")
        payload = summary("2026-12-30", notice(1, "2027-01-05T17:00"), notice(2, "2027-01-09"), notice(3, "2027-01-09"))
        page = report_html(payload, before, COLLECTED, [], NOW)
        self.assertEqual((page.count("새로 확인</span>"), page.count("변경</span>")), (1, 1))
        self.assertIn("마감일 1월 5일 → 1월 9일", page)

    def test_stale_or_incomplete_collection_is_stated(self):
        with TemporaryDirectory() as folder, closing(open_database(Path(folder))) as database:
            self.assertEqual(collection_state(database, NOW.date()), (None, []))
            database.execute("PRAGMA foreign_keys = OFF")
            for source, query, status, moment in (
                ("lh", "a", "success", "2026-12-28T00:00:00.000000+00:00"),
                ("lh", "a", "failed", "2026-12-29T22:00:00.000000+00:00"),
                ("ih", "b", "failed", "2026-12-29T22:00:00.000000+00:00"),
                ("ih", "b", "empty", "2026-12-29T22:10:00.000000+00:00"),
            ):
                database.execute("INSERT INTO collection_run (source_code, mode, started_at, finished_at, status, query_json) "
                                 "VALUES (?, 'collect', ?, ?, ?, ?)", (source, moment, moment, status, query))
            self.assertEqual(collection_state(database, NOW.date()), ("2026-12-29T22:10:00.000000+00:00", ["LH"]))
            stale = report_html(summary("2026-12-30"), None, "2026-12-16T13:45:00+00:00", ["LH"], NOW)
        self.assertIn("오늘 수집한 자료가 없습니다. 12월 16일까지", stale)
        self.assertIn("일부만 확인한 곳: LH", stale)
        self.assertEqual(stale.count("해당하는 공고가 없습니다"), 3)
        self.assertIn("성공한 수집 기록이 없습니다", report_html(summary("2026-12-30"), None, None, [], NOW))

    def test_failed_conversion_keeps_the_summary_and_the_previous_pdf(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "config").mkdir()
            (root / "config/collection.ini").write_text("[collection]\nsources=lh\n[report]\npdf=yes\n", encoding="utf-8")
            reports = root / "data/reports"
            reports.mkdir(parents=True)
            output = reports / "2026-12-30_데일리리포트.pdf"
            output.write_bytes(b"%PDF-old")
            with patch("pdis.batch.datetime") as clock, patch("pdis.pdf_report.find_browser", return_value="browser"), \
                    patch("pdis.pdf_report.subprocess.run") as browser, redirect_stdout(io.StringIO()) as printed:
                clock.now.return_value = NOW
                self.assertEqual(main(root, ["--report"]), 2)
                self.assertIn("PDF 리포트 실패", printed.getvalue())
                self.assertTrue((reports / "2026-12-30_공고요약.json").is_file())
                self.assertEqual(output.read_bytes(), b"%PDF-old")

                def convert(command, **_):
                    target = next(part for part in command if part.startswith("--print-to-pdf="))
                    Path(target.split("=", 1)[1]).write_bytes(b"%PDF-new")

                browser.side_effect = convert
                self.assertEqual(main(root, ["--report"]), 0)
            self.assertEqual(output.read_bytes(), b"%PDF-new")
            self.assertEqual([path.name for path in reports.glob("*.tmp")], [])
            with patch("pdis.pdf_report.find_browser", return_value=None), self.assertRaisesRegex(ValueError, "Edge"):
                print_pdf("", output)

    def test_scheduled_run_logs_output_and_failures(self):
        with TemporaryDirectory() as folder:
            root, streams = Path(folder), (sys.stdout, sys.stderr)
            self.assertEqual(run(root, lambda *_: print("조회 중") or 2), 2)

            def broken(*_):
                raise RuntimeError("중단")

            self.assertEqual(run(root, broken), 1)
            self.assertEqual((sys.stdout, sys.stderr), streams)
            log, = (root / "data/logs").glob("*.log")
            text = log.read_text(encoding="utf-8")
        self.assertIn("조회 중", text)
        self.assertIn("종료 코드 2", text)
        self.assertIn("RuntimeError: 중단", text)


if __name__ == "__main__":
    unittest.main()
