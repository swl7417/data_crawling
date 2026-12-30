import hashlib
import io
import json
import unittest
from contextlib import closing, redirect_stdout
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.attachment_archive import archive_pdf, context_for_notice
from pdis.batch import main
from pdis.daily_summary import SummaryNotice, add_reviewed_housing_facts, add_reviewed_supply_types
from pdis.housing.pdf_notice import application_window, row_context, supply_localities
from pdis.housing.sources.public_api import NoticeRecord
from pdis.storage.database import KST, open_database, start_run, utc_timestamp
from pdis.storage.notices import LocatedNotice, save_notices


class DailySummaryTests(unittest.TestCase):
    def test_official_detail_schedule_requires_exact_notice_and_intact_snapshot(self):
        publisher = "https://example.org/sh/1"
        detail = "https://example.org/seoul/1"
        source_bytes = b"<html>2026-12-22 17:00</html>"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            (root / "config").mkdir()
            (root / "config/collection.ini").write_text("[collection]\nsources=lh\nregions=서울\n", encoding="utf-8")
            with closing(open_database(data)) as database:
                run = start_run(database, source_code="sh_portal", query_json="{}", source_details=("SH", publisher))
                database.execute(
                    "INSERT INTO api_fetch_attempt (run_id,page_number,attempt_number,attempted_at) VALUES(?,1,1,?)",
                    (run, utc_timestamp()),
                )
                database.commit()
                save_notices(database, run, "sh_portal", [
                    LocatedNotice(NoticeRecord("1", "", {"title": "행복주택 입주자 모집", "url": publisher,
                        "region": "서울", "announced_date": "2026-12-13"}), 1, 1, 1),
                ], 0)
            evidence = data / "public-detail.html"
            evidence.write_bytes(source_bytes)
            review_path = data / "official_notice_reviews.json"
            review = {"official_url": publisher, "application_window": {
                "start": "2026-12-21T10:00", "deadline": "2026-12-22T17:00", "note": "인터넷 접수",
                "evidence": {"official_url": detail, "file": evidence.name,
                             "sha256": hashlib.sha256(source_bytes).hexdigest()}}}

            def replay():
                review_path.write_text(json.dumps({"sh_portal": {"1": review}}), encoding="utf-8")
                with patch("pdis.batch.datetime") as clock, redirect_stdout(io.StringIO()):
                    clock.now.return_value = datetime(2026, 12, 16, 20, tzinfo=KST)
                    self.assertEqual(main(root, ["--report"]), 0)
                result = json.loads((data / "reports/2026-12-16_공고요약.json").read_bytes())
                return result["notices"][0]["application"]

            schedule = replay()
            self.assertEqual(schedule["deadline"], "2026-12-22T17:00")
            self.assertEqual(schedule["note"], "인터넷 접수")
            self.assertEqual(schedule["evidence"][0]["official_url"], detail)
            self.assertIsNone(schedule["evidence"][0]["pdf_page"])
            review["official_url"] = detail
            self.assertIsNone(replay()["deadline"])
            review["official_url"] = publisher
            evidence.write_bytes(b"changed")
            self.assertIsNone(replay()["deadline"])

            # A later API deadline means the notice was extended after the review.
            evidence.write_bytes(source_bytes)
            review["application_window"]["resolves_conflict"] = True
            for end, expected in (("2026-12-21", "2026-12-22T17:00"), ("2026-12-30", "2026-12-30")):
                with closing(open_database(data)) as database:
                    run = start_run(database, source_code="sh_portal", query_json="{}", source_details=("SH", publisher))
                    database.execute(
                        "INSERT INTO api_fetch_attempt (run_id,page_number,attempt_number,attempted_at) VALUES(?,1,1,?)",
                        (run, utc_timestamp()),
                    )
                    database.commit()
                    save_notices(database, run, "sh_portal", [
                        LocatedNotice(NoticeRecord("1", "", {"title": "행복주택 입주자 모집", "url": publisher,
                            "region": "서울", "announced_date": "2026-12-13", "application_end_date": end}), 1, 1, 1),
                    ], 0)
                self.assertEqual(replay()["deadline"], expected)

    def test_reviewed_supply_types_use_only_exact_rows_and_current_pdf(self):
        url = "https://example.org/notice"
        def rent(audience, amount):
            return {"unit_type": "22A", "audience": audience, "deposit_krw": amount,
                    "monthly_rent_krw": 10, "evidence": {"pdf_page": 2, "official_url": url, "pdf_path": "a.pdf"}}

        document = {"raw_sha256": "reviewed", "official_url": url, "pdf_path": "a.pdf", "page_count": 3,
                    "rent_terms": [rent("청년(소득有)", 100), rent("청년(소득無)", 80)],
                    "application_windows": [{"start": "2026-12-09T10:00", "end": "2026-12-09T17:00",
                                             "evidence": {"pdf_page": 3}}]}
        group = {"id": "youth", "track": "일반", "audience": "청년", "supply_pages": [2],
                 "application": "youth", "rent_audiences": {"소득 있음": "청년(소득有)", "누락": "대학생"},
                 "eligibility": [{"text": "미혼", "pages": [2]}]}
        shared = {"id": "student", "track": "일반", "audience": "대학생", "application": "youth", "supply_pages": [2],
                  "rent_selections": [{"unit_type": "22A 통합", "published_unit_type": "22A",
                                       "rate_band": "대학생", "published_audience": "청년(소득無)"}],
                  "fact_scopes": {"income_criteria": "대학생"}, "eligibility": [{"text": "대학생", "pages": [2]}]}
        review = {"official_url": url, "locality": "소하동", "unit_groups": {"일반": ["22A"]}, "rent_page": 2,
                  "application_windows": {"youth": {"channel": "인터넷", "pages": [3]}}, "groups": [group, shared]}
        document["state"] = "current"
        current = {"official_url": url, "section": "서울", "current_pdfs": [document],
                   "pre_correction_pdfs": [], "unconfirmed_version_pdfs": []}
        historical = {**current, "current_pdfs": [], "pre_correction_pdfs": [{**document, "state": "pre_correction_reference"}]}
        wrong_notice = {**current, "official_url": "https://example.org/other"}
        unreviewed = {**current, "current_pdfs": [{**document, "raw_sha256": "other"}]}
        with TemporaryDirectory() as folder:
            data = Path(folder)
            (data / "pdf_reviewed_supply_types.json").write_text(json.dumps({"reviewed": review}), encoding="utf-8")
            facts = {"reviewed": {"income_criteria": [{"scope": "대학생", "pages": [3], "value": {"max_krw": 90}}]}}
            (data / "pdf_reviewed_facts.json").write_text(json.dumps(facts), encoding="utf-8")
            notices = [current, historical, wrong_notice, unreviewed]
            add_reviewed_housing_facts(notices, data, ("광명시",))
            add_reviewed_supply_types(notices, data)
        self.assertNotIn("supply_types", historical)
        self.assertNotIn("supply_types", wrong_notice)
        self.assertNotIn("housing_facts", unreviewed)
        supply, student = current["supply_types"]
        verified, missing = supply["rent"]["base_terms"]
        self.assertEqual(verified["deposit_krw"], 100)
        self.assertIsNone(missing["deposit_krw"])
        self.assertEqual(supply["rent"]["state"], "unconfirmed")
        self.assertEqual(supply["application"]["deadline"], "2026-12-09T17:00")
        self.assertEqual(supply["application"]["evidence"][0]["pdf_page"], 3)
        self.assertEqual(student["rent"]["base_terms"][0]["deposit_krw"], 80)
        self.assertEqual(student["rent"]["base_terms"][0]["unit_type"], "22A 통합")
        self.assertEqual(student["eligibility"]["income_criteria"]["value"], {"max_krw": 90})
        self.assertIsNone(supply["eligibility"]["income_criteria"]["value"])

    def test_report_uses_current_notice_and_labels_old_pdf_and_missing_pdf(self):
        original = "https://apply.lh.or.kr/notice/100"
        corrected = "https://apply.lh.or.kr/notice/101"
        missing = "https://apply.lh.or.kr/notice/200"
        old_terms = {
            "page_count": 13, "text_pages": 13, "areas": [],
            "application_windows": [{"start": "2026-12-16T10:00", "end": "2026-12-20T16:00", "page": 13}],
            "rent_terms": [{"complex": "부천옥길", "unit_type": "16", "application_type": "", "audience": "대학생",
                            "deposit_krw": 26856000, "monthly_rent_krw": 111900, "page": 2}],
        }
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / "data"
            (root / "config").mkdir()
            (root / "config" / "collection.ini").write_text("[collection]\nsources=lh\n[report]\npriority_cities=부천시,광명시\n", encoding="utf-8")
            with closing(open_database(data)) as database:
                run = start_run(database, source_code="lh", query_json="{}")
                database.execute(
                    "INSERT INTO api_fetch_attempt (run_id, page_number, attempt_number, attempted_at) VALUES (?,1,1,?)",
                    (run, utc_timestamp()),
                )
                database.commit()
                items = [
                    ("100", "부천 행복주택 모집", "2026-12-07", "2026-12-20", "정정공고중", original),
                    ("101", "[정정공고]부천 행복주택 모집", "2026-12-10", "2026-12-23", "공고중", corrected),
                    ("200", "광명 임대주택 입주자 모집", "2026-12-12", "2026-12-24", "공고중", missing),
                ]
                save_notices(database, run, "lh", [
                    LocatedNotice(NoticeRecord(key, "", {"title": title, "announced_date": posted,
                        "application_start_date": "2026-12-20", "application_end_date": end,
                        "status": status, "url": url, "region": "경기도"}), 1, 1, position)
                    for position, (key, title, posted, end, status, url) in enumerate(items, 1)
                ], 0)
                with patch("pdis.attachment_archive.parse_pdf", return_value=old_terms):
                    archive_pdf(database, data, context_for_notice(database, "lh", "100", "부천시"),
                                "원공고.pdf", b"%PDF-example")
            review = {hashlib.sha256(b"%PDF-example").hexdigest(): {
                "marriage_proof_deadline": [{"scope": "예비신혼부부", "pages": [12], "value": {"deadline_text": "입주 전"}}],
                "dual_residence_registration": [{"scope": "두 사람", "pages": [13], "value": None}],
            }}
            (data / "pdf_reviewed_facts.json").write_text(json.dumps(review), encoding="utf-8")
            notice_review = {"official_url": corrected, "correction_scope": {"section": "신청서류"}}
            (data / "official_notice_reviews.json").write_text(json.dumps({"lh": {
                "101": notice_review, "200": {"official_url": original},
            }}), encoding="utf-8")
            with patch("pdis.batch.datetime") as clock, patch("pdis.batch.run_api") as network, redirect_stdout(io.StringIO()):
                clock.now.return_value = datetime(2026, 12, 16, 20, tzinfo=KST)
                self.assertEqual(main(root, ["--report"]), 0)
                report_path = data / "reports" / "2026-12-16_공고요약.md"
                first = report_path.read_bytes()
                first_json = report_path.with_suffix(".json").read_bytes()
                self.assertEqual(main(root, ["--report"]), 0)
                self.assertEqual(report_path.read_bytes(), first)
                self.assertEqual(report_path.with_suffix(".json").read_bytes(), first_json)
                network.assert_not_called()
            payload = json.loads(first_json)
            correction, no_attachment = payload["notices"]
            self.assertEqual(correction["external_id"], "101")
            self.assertEqual(correction["application"]["deadline"], "2026-12-23")
            self.assertIsNone(correction["application"]["evidence"][0]["pdf_page"])
            self.assertEqual(correction["rent_state"], "unconfirmed")
            self.assertEqual(correction["rent_terms"], [])
            reference_pdf, = correction["pre_correction_pdfs"]
            self.assertEqual(reference_pdf["state"], "pre_correction_reference")
            self.assertEqual(reference_pdf["official_url"], original)
            self.assertEqual(reference_pdf["application_windows"][0]["evidence"]["pdf_page"], 13)
            term, = reference_pdf["rent_terms"]
            self.assertEqual((term["audience"], term["deposit_krw"], term["monthly_rent_krw"]),
                             ("대학생", 26856000, 111900))
            self.assertEqual(term["evidence"]["pdf_page"], 2)
            self.assertEqual(no_attachment["current_pdfs"], [])
            self.assertEqual(correction["official_notice_review"], notice_review)
            self.assertNotIn("official_notice_review", no_attachment)
            marriage = correction["housing_facts"]["marriage_proof_deadline"]
            self.assertEqual(marriage["state"], "unconfirmed")
            entry, = marriage["entries"]
            self.assertEqual(entry["state"], "pre_correction_reference")
            self.assertEqual(entry["value"], {"deadline_text": "입주 전"})
            self.assertEqual(entry["evidence"][0]["official_url"], original)
            self.assertEqual(entry["evidence"][0]["pdf_page"], 12)
            registration, = correction["housing_facts"]["dual_residence_registration"]["entries"]
            self.assertIsNone(registration["value"])
            self.assertEqual(registration["evidence"][0]["kind"], "pdf_context")
            self.assertTrue(all(fact == {"state": "unconfirmed", "entries": []}
                                for fact in no_attachment["housing_facts"].values()))
            self.assertEqual(payload["priority_week"]["matching_official_urls"], [corrected, missing])
            output = first.decode()
            self.assertEqual(output.count("#### "), 2)
            current, reference = output.split("**정정 전 PDF 참고**", 1)
            self.assertIn(corrected, current)
            self.assertIn(original, current)
            self.assertIn("2026-12-23", current)
            self.assertIn("정정본 PDF 미보관", current)
            self.assertNotIn("26,856,000", current)
            self.assertIn("26,856,000 | 111,900", reference)
            self.assertIn("#page=13", reference)
            self.assertIn("#page=2", reference)
            no_pdf = reference.split("## 광명시", 1)[1]
            self.assertIn(missing, no_pdf)
            self.assertIn("로컬 PDF 미보관", no_pdf)
            self.assertNotIn("#page=", no_pdf)

    def test_merged_lh_audience_and_gh_supply_city_have_distinct_evidence(self):
        rows = [
            ["공급형", "공급대상", "임대보증금(천원)", "월임대료(원)"],
            ["16", "대학생 계층\n청년 계층", "26,856", "111,900"],
            [None, None, "28,436", "118,480"],
        ]
        _, rents = row_context(rows, 2, 1)
        self.assertEqual([(row["audience"], row["deposit_krw"], row["page"]) for row in rents],
                         [("대학생 계층", 26856000, 2), ("청년 계층", 28436000, 2)])
        self.assertEqual(supply_localities([
            ["구분", "광명"], ["모집단위", "소하동"], ["모집인원", "6"],
        ], 1), [{"city": "광명", "locality": "소하동", "page": 1}])

    def test_metro_report_keeps_priority_order_and_falls_back_to_api_evidence(self):
        def notice(source, title, region, **fields):
            return SummaryNotice(source, [{"title": title, "region": region, "announced_date": "2026-12-08",
                "application_end_date": "2026-12-18", "url": "https://example.org/notice", **fields}])

        rows = [notice("lh", "부천시 행복주택", "경기도"), notice("gh", "광명시 매입임대", "경기도"),
                notice("sh_portal", "동작 행복주택", "서울특별시"), notice("gh", "안양 행복주택", "경기"),
                notice("myhome", "옹진백령 영구임대", "인천광역시", complex="옹진백령",
                       deposit_krw=2700000, rent_krw=55000),
                notice("ih", "인천 국민임대 예비입주자 모집", None, category="일반임대"),
                notice("ih", "인천 행복주택 예비입주자 선정 결과 발표", None, category="일반임대")]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "config").mkdir()
            config = root / "config" / "collection.ini"
            report = root / "data/reports/2026-12-16_공고요약.md"
            with patch("pdis.daily_summary.load_notices", return_value=rows), patch("pdis.batch.datetime") as clock, redirect_stdout(io.StringIO()):
                clock.now.return_value = datetime(2026, 12, 16, 20, tzinfo=KST)
                config.write_text("[collection]\nsources=lh\n", encoding="utf-8")
                self.assertEqual(main(root, ["--report"]), 0)
                metro = report.read_text(encoding="utf-8")
                payload = json.loads(report.with_suffix(".json").read_text(encoding="utf-8"))
                config.write_text("[collection]\nsources=lh\n[report]\npriority_cities=부천시,광명시\n", encoding="utf-8")
                self.assertEqual(main(root, ["--report"]), 0)
            output = report.read_text(encoding="utf-8")
        self.assertEqual([line for line in metro.splitlines() if line.startswith("## ")],
                         ["## 서울", "## 경기", "## 인천", "## 수집 상태"])
        self.assertEqual({notice["title"]: notice["section"] for notice in payload["notices"]}, {
            "부천시 행복주택": "경기", "광명시 매입임대": "경기", "안양 행복주택": "경기", "동작 행복주택": "서울",
            "옹진백령 영구임대": "인천", "인천 국민임대 예비입주자 모집": "인천"})
        self.assertEqual(payload["priority_week"]["cities"], ["서울", "경기", "인천"])
        self.assertEqual(len(payload["priority_week"]["unconfirmed_official_urls"]), 6)
        sections = [line for line in output.splitlines() if line.startswith("## ")]
        self.assertEqual(sections[:5], ["## 부천시", "## 광명시", "## 서울", "## 경기", "## 인천"])
        self.assertEqual(output.count("#### 부천시 행복주택"), 1)
        self.assertEqual(output.count("#### 광명시 매입임대"), 1)
        self.assertIn("인천 국민임대 예비입주자 모집", output)
        self.assertNotIn("선정 결과 발표", output)
        self.assertIn("2,700,000 | 55,000 | [API 공급정보]", output)
        self.assertNotIn("#page=", output)

    def test_joined_rent_cells_and_daily_hours_preserve_their_pdf_evidence(self):
        rows = [["공급형", "공급대상", "기본임대조건(원)", None], [None, None, "임대보증금", "월임대료"],
                ["14A", "대학생", "46,920,000", "160,310"], [None, "청년(소득無)", None, None],
                [None, None, "49,680,000", "169,740"], [None, "청년(소득有)", None, None]]
        cells = [[None] * 4 for _ in rows]
        cells[2][1], cells[3][1], cells[5][1] = ((0, 0, 1, 20), (0, 20, 1, 40), (0, 40, 1, 60))
        cells[2][2], cells[4][2] = (1, 0, 2, 38), (1, 38, 2, 60)
        _, terms = row_context(rows, 3, 1, cells=cells)
        self.assertEqual([(row["audience"], row["deposit_krw"], row["page"]) for row in terms], [
            ("대학생 / 청년(소득無)", 46920000, 3), ("청년(소득有)", 49680000, 3),
        ])
        window = application_window("2025.04.07.(월)~04.10.(목) (10:00~17:00)", 3, 1, 2)
        self.assertEqual((window["end"], window["page"], window["daily_hours"]), ("2025-04-10T17:00", 3, True))
