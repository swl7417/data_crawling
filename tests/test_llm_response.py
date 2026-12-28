import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.batch import main
from pdis.llm_context import build_context
from pdis.llm_response import text_numbers

URL = "https://example.org/notice"
PDF = [{"kind": "pdf", "official_url": URL, "pdf_page": 2}]


def supply(name, deposit, deadline):
    return {"title": "26년 2차 청년 매입임대", "source": "gh", "external_id": name, "official_url": URL, "supply_type": {
        "id": name, "locality": "광명시", "audience": "청년", "priority": 2,
        "application": {"state": "verified_in_pdf", "start": "2026-12-10T10:00", "deadline": deadline, "evidence": PDF},
        "rent": {"base_terms": [{"state": "verified_in_pdf", "unit_type": "39A", "deposit_krw": deposit,
                                 "monthly_rent_krw": 85_000, "evidence": PDF}]},
        "eligibility": {
            "income_criteria": {"state": "verified_in_pdf", "evidence": PDF, "note": "1인 가구 20%p 가산이 반영되어 있다.",
                                "value": {"monthly_max_krw_by_household_size": {"1": 4_576_036}, "two_person_percent": 110}},
            "expected_move_in": {"state": "unconfirmed", "value": None, "evidence": PDF, "note": "계약 후 60일 이내 입주"},
        }}}


class LlmResponseTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("context.json", build_context({
            "summary_date": "2026-12-24", "timezone": "Asia/Seoul", "coverage": {}, "match_count": 2,
            "query": {"start": None, "end": None}, "unconfirmed_dates": [],
            "matches": [supply("closed", 150_000_000, "2026-12-11T17:00"),
                        supply("open", 99_000_000, "2026-12-30T17:00")]}))

    def write(self, name, value, encoding="utf-8"):
        (self.root / name).write_text(json.dumps(value, ensure_ascii=False), encoding=encoding)

    def check(self, *statements, status=None):
        rows = [dict(zip(("group_id", "state", "text", "citations"), row)) if isinstance(row, tuple) else row
                for row in statements]
        self.write("response.json", {"schema_version": 1, "kind": "housing_notice_llm_response", "statements": rows})
        with (patch("pdis.batch.open_database") as database, patch("pdis.batch.run_api") as network,
              redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as errors):
            code = main(self.root, ["--check-llm-response", "context.json", "response.json"])
            database.assert_not_called()
            network.assert_not_called()
        if status is not None:
            self.assertEqual(code, status)
            return errors.getvalue()
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0 if result["status"] == "accepted" else 1)
        return result

    def codes(self, *row):
        return [error["code"] for error in self.check(row)["errors"]]

    def test_cited_answer_is_accepted_with_its_evidence(self):
        result = self.check(
            ("S1", "confirmed", "2026년 12월 11일 오후 5시에 마감됐습니다.", ["S1.application"]),
            ("S1", "confirmed", "39A형 보증금은 1억 5,000만 원, 월세는 8만5천원입니다.", ["S1.rent.1", "S1.rent.1"]),
            ("S1", "confirmed", "1인 가구 상한 4,576,036원에는 20%p 가산이 반영됐고 2인 가구는 110%입니다.", ["S1.income_criteria"]),
            ("S1", "unconfirmed", "입주 예정월은 미확인이며 계약 후 60일 이내 입주합니다.", ["S1.expected_move_in"]))
        self.assertEqual((result["status"], result["errors"]), ("accepted", []))
        self.assertEqual(result["statements"][1]["evidence"], [{"citation_id": "S1.rent.1", **PDF[0]}])
        self.assertEqual(result["unanswered_groups"], ["S2"])
        self.assertEqual(result["review"], "needs_human_review")
        self.assertEqual(self.codes("S2", "confirmed", "현재 접수 중입니다.", ["S2.application"]), [])
        self.assertEqual(self.codes("S1", "confirmed", "접수 중이 아닙니다.", ["S1.application"]), [])

    def test_unsupported_claims_are_rejected(self):
        for expected, *row in (
            ("missing_citation", "S1", "confirmed", "마감됐습니다.", []),
            ("unknown_citation", "S1", "confirmed", "마감됐습니다.", ["S1.deadline"]),
            ("unknown_group", "S9", "confirmed", "마감됐습니다.", ["S1.application"]),
            ("mixed_supply", "S1", "confirmed", "보증금은 9,900만 원입니다.", ["S2.rent.1"]),
            ("mixed_supply", "S1", "confirmed", "S2와 마감일이 같습니다.", ["S1.application"]),
            ("unconfirmed_as_confirmed", "S1", "confirmed", "계약 후 60일 이내 입주합니다.", ["S1.expected_move_in"]),
            ("unconfirmed_not_stated", "S1", "unconfirmed", "곧 입주합니다.", ["S1.expected_move_in"]),
            ("confirmed_as_unconfirmed", "S1", "unconfirmed", "마감일은 미확인입니다.", ["S1.application"]),
            ("application_status_conflict", "S1", "confirmed", "지금 신청하세요.", ["S1.application"]),
            ("eligibility_verdict", "S1", "confirmed", "신청 자격이 됩니다.", ["S1.income_criteria"]),
            ("unsupported_number", "S1", "confirmed", "보증금은 약 1억 4,000만 원입니다.", ["S1.rent.1"]),
            ("unsupported_number", "S1", "confirmed", "월세는 -85,000원입니다.", ["S1.rent.1"]),
            ("unsupported_number", "S1", "confirmed", "보증금은 −1억 5,000만 원입니다.", ["S1.rent.1"]),
            ("unsupported_number", "S1", "confirmed", "월세는 85,000원입니다.", ["S1.application"]),
            ("invalid_statement", "S1", "확정", "마감됐습니다.", ["S1.application"]),
        ):
            with self.subTest(expected=expected, text=row[2]):
                self.assertEqual(self.codes(*row), [expected])
        good = ("S1", "confirmed", "마감됐습니다.", ["S1.application"])
        result = self.check(good, "문장")
        self.assertEqual([(error["statement"], error["code"]) for error in result["errors"]], [(2, "invalid_statement")])
        self.assertEqual(result["statements"], [])
        self.assertEqual([error["code"] for error in self.check()["errors"]], ["no_statements"])

    def test_empty_context_and_unreadable_files_are_distinguished(self):
        context = json.loads((self.root / "context.json").read_text(encoding="utf-8"))
        self.write("context.json", {**context, "supplies": []}, encoding="utf-16")
        self.assertEqual(self.check()["status"], "accepted")
        self.write("context.json", {**context, "kind": "other"})
        self.assertIn("--llm-context", self.check(status=1))
        self.write("context.json", {**context, "supplies": [{}]})
        self.assertIn("필수 항목", self.check(status=1))
        (self.root / "context.json").write_text("{", encoding="utf-8")
        self.assertIn("JSON 형식", self.check(status=1))

    def test_korean_amounts(self):
        for text, expected in (("1억 5,000만 원", {150_000_000}), ("3만5천원", {35_000}), ("1억 2순위", {10**8, 2}),
                               ("1,2순위", {1, 2}), ("59.98㎡", {Decimal("59.98")}), ("오전 12시 30분", {0, 30}),
                               ("1만 500원", {10_500}), ("150,000,000", {150_000_000}),
                               ("−1억 5,000만 원", {-150_000_000}), ("2026-12-29", {2026, 12, 29}),
                               ("2026.12.29", {2026, 12, 29}), ("1억-2억", {10**8, 2 * 10**8}),
                               ("5만원–10만원", {50_000, 100_000}), ("19-39세", {19, 39}), ("보증금-5만원", {-50_000}),
                               ("–5만원", {-50_000}), ("－5만원", {-50_000}), ("△5만원", {-50_000}),
                               ("마이너스 5만원", {-50_000})):
            self.assertEqual(text_numbers(text), {Decimal(value) for value in expected}, text)
