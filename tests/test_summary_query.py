import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.batch import main
from pdis.llm_context import application_status, build_context


class SummaryQueryTests(unittest.TestCase):
    def test_explicit_supply_city_wins_over_incomplete_notice_cities(self):
        supply = {"id": "gwangmyeong", "locality": "경기도 광명시 소하동", "audience": "청년",
                  "application": {"state": "unconfirmed", "start": None, "deadline": None}}
        notice = {"section": "경기", "region_codes": ["41"], "cities": ["부천시"], "title": "지역별 공고",
                  "official_url": "https://example.org/notice", "source": "gh", "external_id": "1",
                  "supply_types": [supply, {**supply, "id": "unspecified", "locality": ""},
                                   {**supply, "id": "district", "locality": "옥길지구"}]}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "summary.json"
            for section in ("경기", "부천시"):
                path.write_text(json.dumps({"schema_version": 1, "notices": [{**notice, "section": section}]}),
                                encoding="utf-8")
                for region, expected in (("광명", ["gwangmyeong"]), ("부천", ["unspecified", "district"]),
                                         ("경기", ["gwangmyeong", "unspecified", "district"])):
                    with self.subTest(section=section, region=region), redirect_stdout(io.StringIO()) as output:
                        self.assertEqual(main(root, ["--query", region, "청년", "--summary", path.name]), 0)
                        self.assertEqual([row["supply_type"]["id"] for row in json.loads(output.getvalue())["matches"]],
                                         expected)

    def test_llm_context_keeps_supply_citations_and_withholds_unconfirmed_values(self):
        url = "https://example.org/notice"
        pdf = [{"kind": "pdf", "official_url": url, "pdf_page": 2, "pdf_path": "../notice.pdf"}]
        context = [{**pdf[0], "kind": "pdf_context"}]
        supply = {
            "id": "rank-2", "locality": "광명시 소하동", "audience": "청년", "priority": 2,
            "application": {"state": "verified_in_pdf", "start": "2026-12-11", "deadline": "2026-12-12",
                            "evidence": pdf},
            "rent": {"base_terms": [
                {"state": "verified_in_pdf", "unit_type": "39", "deposit_krw": 100_000, "monthly_rent_krw": 0,
                 "evidence": pdf},
                {"state": "unconfirmed", "unit_type": "44", "deposit_krw": 200_000, "monthly_rent_krw": 100,
                 "evidence": []},
            ]},
            "eligibility": {
                "requirements": [{"text": "무주택 청년", "evidence": pdf}],
                "expected_move_in": {"state": "verified_in_pdf", "value": "2027-01", "evidence": context,
                                     "note": "예정 월은 2027-01"},
                "asset_criteria": {"state": "verified_in_pdf", "value": {"total_assets_max_krw": 1}, "evidence": pdf,
                                   "scope": "신청자 본인", "note": "가산이 금액에 반영되어 있다."},
                "premarital_cohabitation": {"state": "unconfirmed", "value": None, "evidence": context,
                                            "note": "허용 여부가 명시되지 않았다."},
                "dual_residence_registration": {"state": "unconfirmed", "value": "가능", "evidence": context,
                                                "note": "두 사람 전입 가능 후보"},
                "marriage_proof_deadline": {"state": "pre_correction_reference", "value": "2026-12-31",
                                           "evidence": pdf, "note": "2026-12-31까지", "scope": "예비신혼부부"},
                "income_criteria": {"state": "verified_in_pdf", "value": "기준",
                                    "document_state": "unconfirmed_pdf_version", "evidence": pdf},
            },
        }
        other = {**supply, "id": "rank-3", "priority": 3}
        unscheduled = {**supply, "id": "unknown", "application": {"state": "unconfirmed", "start": None,
                                                                  "deadline": None, "evidence": context}}
        notice = {"section": "광명시", "title": "청년 매입임대", "official_url": url, "source": "gh",
                  "external_id": "1", "supply_types": [supply, other, unscheduled]}
        snapshot = {"schema_version": 1, "date": "2026-12-17", "timezone": "Asia/Seoul", "notices": [notice]}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "summary.json"
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            args = ["--llm-context", "광명", "청년", "--rank", "2", "--summary", path.name, "--from", "2026-12-11"]
            with (patch("pdis.batch.open_database") as database, patch("pdis.batch.run_api") as network,
                  redirect_stdout(io.StringIO()) as output):
                self.assertEqual(main(root, args), 0)
                database.assert_not_called()
                network.assert_not_called()
            payload = json.loads(output.getvalue())
            self.assertEqual((payload["match_count"], payload["unconfirmed_date_count"]), (1, 1))
            self.assertNotIn("rank-3", output.getvalue())
            self.assertNotIn("pdf_path", output.getvalue())
            self.assertNotIn("summary_path", output.getvalue())
            confirmed, pending = payload["supplies"]
            self.assertEqual((confirmed["date_match"], pending["date_match"]), ("match", "unconfirmed_dates"))
            facts = {item["citation_id"]: item for item in confirmed["facts"]}
            self.assertEqual(facts["S1.application"]["value"]["deadline"], "2026-12-12")
            self.assertEqual(facts["S1.application"]["evidence"], [{"kind": "pdf", "official_url": url, "pdf_page": 2}])
            self.assertEqual(facts["S1.rent.1"]["value"], {"deposit_krw": 100_000, "monthly_rent_krw": 0})
            self.assertIsNone(facts["S1.rent.2"]["value"])
            self.assertEqual(facts["S1.requirement.1"]["value"], "무주택 청년")
            self.assertEqual(facts["S1.expected_move_in"]["state"], "unconfirmed")
            self.assertEqual(facts["S1.marriage_proof_deadline"]["state"], "pre_correction_reference")
            self.assertIsNone(facts["S1.marriage_proof_deadline"]["value"])
            self.assertEqual(facts["S1.income_criteria"]["state"], "unconfirmed_pdf_version")
            self.assertIsNone(facts["S1.income_criteria"]["value"])
            self.assertEqual(pending["facts"][0]["citation_id"], "S2.application")
            self.assertIsNone(pending["facts"][0]["value"])
            self.assertEqual((facts["S1.asset_criteria"]["scope"], facts["S1.asset_criteria"]["note"]),
                             ("신청자 본인", "가산이 금액에 반영되어 있다."))
            self.assertEqual(facts["S1.premarital_cohabitation"]["note"], "허용 여부가 명시되지 않았다.")
            self.assertEqual(facts["S1.marriage_proof_deadline"]["scope"], "예비신혼부부")
            self.assertIsNone(facts["S1.dual_residence_registration"]["value"])
            for withheld in ("expected_move_in", "marriage_proof_deadline", "dual_residence_registration"):
                self.assertNotIn("note", facts[f"S1.{withheld}"])

    def test_llm_context_marks_closed_and_unfiltered_applications(self):
        window = {"start": "2026-12-11T10:00", "deadline": "2026-12-17T17:00"}
        for day, status in (("2026-12-10", "upcoming"), ("2026-12-11", "open"), ("2026-12-17", "closes_on_summary_date"),
                            ("2026-12-18", "closed"), (None, "unconfirmed")):
            self.assertEqual(application_status(window, day), status)
        self.assertEqual(application_status(None, "2026-12-18"), "unconfirmed")
        self.assertEqual(application_status({"deadline": "2026-12-17"}, "2026-12-18"), "closed")
        self.assertEqual(application_status({"deadline": "2026-12-19"}, "2026-12-18"), "unconfirmed")

        supply = {"id": "1", "locality": "서울", "audience": "청년", "rent": {}, "application": {
            **window, "state": "verified_in_pdf",
            "evidence": [{"kind": "pdf", "official_url": "https://example.org/notice", "pdf_page": 1}]}}
        item = {"title": "공고", "source": "sh", "external_id": "1", "official_url": "https://example.org/notice",
                "supply_type": supply}
        result = {"summary_date": "2026-12-24", "timezone": "Asia/Seoul", "coverage": {}, "match_count": 1,
                  "matches": [item], "unconfirmed_dates": [], "query": {"start": None, "end": None}}
        for start, expected in ((None, "no_date_filter"), ("2026-12-01", "match")):
            result["query"]["start"] = start
            group, = build_context(result)["supplies"]
            self.assertEqual((group["date_match"], group["application_status"]), (expected, "closed"))

    def test_cli_filters_supply_types_and_preserves_evidence_and_unknowns(self):
        url = "https://example.org/notice"
        evidence = [{"official_url": url, "pdf_page": 2, "pdf_path": "../notice.pdf"}]
        supply = {"locality": "광명시 소하동", "audience": "청년", "id": "rank-2", "priority": 2,
                  "application": {"state": "verified_in_pdf", "start": "2026-12-10T10:00",
                                  "deadline": "2026-12-11T17:00", "evidence": evidence},
                  "rent": {"state": "unconfirmed", "base_terms": []},
                  "eligibility": {"marriage_proof_deadline": {"state": "unconfirmed", "value": None}}}
        unknown = {**supply, "id": "unknown-schedule",
                   "application": {"state": "unconfirmed", "start": None, "deadline": None, "evidence": []}}
        notice = {"section": "광명시", "region_codes": ["41"], "title": "청년 매입임대", "official_url": url,
                  "source": "gh", "external_id": "1", "supply_types": [supply, unknown,
                        {**supply, "id": "rank-3", "priority": 3}, {**supply, "id": "newlywed", "audience": "예비신혼부부"}]}
        snapshot = {"schema_version": 1, "date": "2026-12-17", "timezone": "Asia/Seoul", "notices": [notice]}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "summary.json"
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            filters = ["--query", "광명", "청년", "--rank", "2", "--summary", path.name]
            with patch("pdis.batch.open_database") as database, patch("pdis.batch.run_api") as network:
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(root, [*filters, "--from", "2026-12-11", "--to", "2026-12-11"]), 0)
                result = json.loads(output.getvalue())
                self.assertEqual(result["match_count"], 1)
                self.assertEqual(result["matches"][0]["supply_type"], supply)
                self.assertEqual(result["unconfirmed_dates"][0]["supply_type"], unknown)

                metro = {**notice, "section": "경기", "cities": ["광명시", "수원시"]}
                path.write_text(json.dumps({**snapshot, "notices": [metro]}), encoding="utf-8")
                for region, count in (("광명", 2), ("광명시", 2), ("경기", 2), ("수원", 0), ("서울", 0)):
                    output = io.StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(root, ["--query", region, *filters[2:]]), 0)
                    self.assertEqual(json.loads(output.getvalue())["match_count"], count, region)

                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(root, [*filters, "--from", "2026-12-12"]), 0)
                self.assertEqual(json.loads(output.getvalue())["matches"], [])

                with redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(main(root, [*filters, "--from", "2026-12-12", "--to", "2026-12-11"]), 1)
                self.assertIn("시작일은 종료일 이하", errors.getvalue())
                database.assert_not_called()
                network.assert_not_called()
