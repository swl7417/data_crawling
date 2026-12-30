import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.batch import main
from pdis.commentary import build_report_context, commentary_paths, load_commentary
from pdis.pdf_report import report_html
from pdis.storage.database import KST

NOW = datetime(2026, 12, 31, 7, 30, tzinfo=KST)
URL = "https://example.org/notice"
API = {"kind": "api", "official_url": URL, "pdf_page": None}
PDF = [{"kind": "pdf", "official_url": URL, "pdf_page": 2}]


def notice(number, deadline="2027-01-06T17:00", start="2027-01-04", status="접수 예정", **fields):
    application = {"start": start, "deadline": deadline, "schedule_conflict": False, "evidence": [API], **fields.pop("application", {})}
    return {"section": "서울", "cities": [], "title": f"공고 {number}호", "source": "lh", "external_id": str(number), "posted_date": "2026-12-20",
            "official_url": URL, "application_status": status, "application": application, "rent_state": "unconfirmed", "rent_terms": [], **fields}


def term(deposit, rent):
    return {"complex": "양원S2BL", "unit_type": None, "audience": None, "deposit_krw": deposit, "monthly_rent_krw": rent, "evidence": API}


SUPPLY = {"id": "a", "locality": "수원시", "track": "일반", "audience": "청년", "application": {
              "state": "verified_in_pdf", "start": "2027-01-04", "deadline": "2027-01-28", "channel": "온라인", "evidence": PDF},
          "eligibility": {"requirements": [{"text": "무주택 청년", "evidence": PDF}]}}


class CommentaryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.summary = self.root / "2026-12-31_공고요약.json"

    def save(self, *notices):
        payload = {"schema_version": 1, "date": "2026-12-31", "timezone": "Asia/Seoul", "notices": list(notices)}
        self.summary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return payload, build_report_context(payload)

    def answer(self, context, *rows, **changes):
        keys = ("section", "group_id", "state", "text", "citations")
        value = {"schema_version": 1, "kind": "housing_notice_llm_response", "context_id": context["context_id"],
                 "statements": [dict(zip(keys, row)) for row in rows], **changes}
        commentary_paths(self.summary)[1].write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return load_commentary(self.summary)

    def test_context_covers_open_notices_and_keeps_unknowns_empty(self):
        stages = [{"scope": "1순위", "start": "2026-12-28", "deadline": "2026-12-29"}, {"scope": "2순위", "start": "2027-01-05", "deadline": "2027-01-05"}]
        _, context = self.save(
            notice(1, rent_terms=[term(34_000_000, None)], notice_details={
                "eligibility": ["무주택 청년"], "supply": "4세대", "channels": ["등기우편"], "channel_notes": ["방문 불가"]}),
            notice(2, status="마감"), notice(3, application={"schedule_conflict": True}, supply_types=[SUPPLY]),
            notice(4, supply_types=[SUPPLY, SUPPLY]), notice(5, None, None, application={"stages": stages}))
        groups = context["supplies"]
        self.assertEqual([(group["group_id"], group["notice"]["external_id"]) for group in groups],
                         [("S1", "1"), ("S2", "3"), ("S3", "4"), ("S4", "4"), ("S5", "5")])
        facts = {fact["citation_id"]: fact for group in groups for fact in group["facts"]}
        self.assertEqual((facts["S1.rent.1"]["value"], facts["S1.rent.1"]["unit"]), ({"deposit_krw": 34_000_000}, {"complex": "양원S2BL"}))
        self.assertEqual(facts["S1.application_method"]["value"], {"channels": ["등기우편"], "channel_notes": ["방문 불가"]})
        self.assertEqual({facts[key]["state"] for key in ("S1.application", "S1.requirement.1", "S1.supply_count")}, {"stated_in_source"})
        for key in ("S2.application", "S2.rent.1", "S2.requirement.1", "S2.supply_count", "S2.application_method"):
            self.assertEqual((facts[key]["state"], facts[key]["value"]), ("unconfirmed", None))
        self.assertEqual(facts["S3.application"]["state"], "verified_in_pdf")
        self.assertEqual([group["application_status"] for group in groups], ["upcoming", "unconfirmed", "upcoming", "upcoming", "upcoming"])
        self.assertNotIn("pdf_path", json.dumps(context))

    def test_only_checked_commentary_for_the_same_data_reaches_the_report(self):
        payload, context = self.save(notice(1, rent_terms=[term(34_000_000, 136_000)]), notice(2, supply_types=[SUPPLY]))
        self.assertEqual(load_commentary(self.summary), ([], None))
        good = (("notice", "S2", "confirmed", "무주택 <청년> 대상입니다.", ["S2.requirement.1"]),
                ("priority", "S1", "confirmed", "양원S2BL은 보증금 3,400만원에 월세 136,000원입니다.", ["S1.rent.1"]),
                ("priority", "S1", "unconfirmed", "신청 자격은 미확인입니다.", ["S1.requirement.1"]))
        entries, issue = self.answer(context, *good)
        self.assertIsNone(issue)
        self.assertEqual([(entry["section"], entry["title"], len(entry["statements"])) for entry in entries],
                         [("notice", "공고 2호", 1), ("priority", "공고 1호", 2)])
        page = report_html(payload, None, NOW.isoformat(), [], NOW, entries, issue)
        self.assertLess(page.index("먼저 볼 공고 (1건)"), page.index("7일 안에 마감 ("))
        self.assertLess(page.index("접수 중이거나 예정 ("), page.index("공고별 해설 (1건)"))
        self.assertIn("월세 136,000원입니다. 신청 자격은 미확인입니다.<small>근거 API 공급정보</small>", page)
        self.assertIn("무주택 &lt;청년&gt; 대상입니다.<small>근거 공고문 PDF 2쪽</small>", page)

        for reason, rows, changes in (
            ("인용한 항목에 없는 숫자", [("priority", "S1", "confirmed", "보증금 5,000만원입니다.", ["S1.rent.1"])], {}),
            ("다른 공급유형", [("priority", "S1", "confirmed", "S2보다 쌉니다.", ["S1.rent.1"])], {}),
            ("section 값", [("best", *good[1][1:])], {}), ("바뀌었습니다", good, {"context_id": "old"}),
            ("statements 목록", good, {"statements": None}), ("문장 항목", good, {"statements": ["x"]}),
        ):
            with self.subTest(reason=reason):
                entries, issue = self.answer(context, *rows, **changes)
                self.assertEqual(entries, [])
                self.assertIn(reason, issue)
                page = report_html(payload, None, NOW.isoformat(), [], NOW, entries, issue)
                self.assertIn("해설 없이 수집한 자료만 표시합니다", page)
                self.assertNotIn("먼저 볼 공고", page)
        self.answer(context, *good)
        self.save(notice(1, "2027-01-08", rent_terms=[term(34_000_000, 136_000)]), notice(2, supply_types=[SUPPLY]))
        self.assertIn("바뀌었습니다", load_commentary(self.summary)[1])

    def test_check_llm_response_rejects_a_stale_report_response(self):
        _, context = self.save(notice(1))
        input_path, response_path = commentary_paths(self.summary)
        input_path.write_text(json.dumps(context), encoding="utf-8")
        row = ("notice", "S1", "confirmed", "접수 마감은 1월 6일입니다.", ["S1.application"])
        for context_id, expected in ((context["context_id"], "accepted"), ("old", "rejected"), (None, "rejected")):
            with self.subTest(context_id=context_id):
                self.answer(context, row, context_id=context_id)
                output = io.StringIO()
                with redirect_stdout(output):
                    main(self.root, ["--check-llm-response", str(input_path), str(response_path)])
                result = json.loads(output.getvalue())
                self.assertEqual(result["status"], expected)
                if expected == "rejected":
                    self.assertEqual(result["errors"][0]["code"], "stale_context")

    def test_command_saves_the_context_without_network_or_database(self):
        (self.root / "config").mkdir()
        (self.root / "config/collection.ini").write_text("[collection]\nregions=서울\nsources=sh_portal\n[period]\nlookback_days=45\n", encoding="utf-8")
        reports = self.root / "data/reports"
        reports.mkdir(parents=True)
        self.summary = reports / self.summary.name
        _, context = self.save(notice(1))
        with patch("pdis.batch.open_database") as database, patch("pdis.batch.run_api") as network, redirect_stdout(io.StringIO()):
            self.assertEqual(main(self.root, ["--report-context"]), 0)
            database.assert_not_called()
            network.assert_not_called()
        self.assertEqual(json.loads(commentary_paths(self.summary)[0].read_text(encoding="utf-8")), json.loads(json.dumps(context)))


if __name__ == "__main__":
    unittest.main()
