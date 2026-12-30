import io
import json
import unittest
from contextlib import closing, redirect_stdout
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.batch import main
from pdis.pdf_report import report_html
from pdis.sh_schedule import detail_links, is_same_notice, load_schedules, parse_details, parse_schedule, text_lines
from pdis.storage.database import KST

LIST = "https://housing.seoul.go.kr/site/main/sh/publicLease/list?supplyType=publicLease&cp=1"
VIEW = "https://housing.seoul.go.kr/site/main/sh/publicLease/view?seq={}&cp=1&supplyType=publicLease"
TITLE = "장기전세 입주자 모집공고"


def row(position, number, title=TITLE, posted="2026-12-21"):
    return (f'<tr><td>1</td><td>장기전세</td><td><!-- <a href="/site/main/sh/publicLease/view?seq={position}&cp=1&amp;'
            f'supplyType=publicLease"></a>-->{title}</td><td>{posted}</td><td>2027-05-20</td><td><a href='
            f'"https://www.i-sh.co.kr/main/lay2/program/S1T294C295/www/brd/m_241/view.do?seq={number}">바로가기</a></td></tr>')


def listing(*rows):
    return f"<table>{''.join(rows)}</table>".encode()


def detail(*lines, title=TITLE, posted="2026. 12. 21."):
    return "".join(f"<p><span>{line}</span></p>" for line in ("제목", title, "공고일", posted, "상세 정보", *lines)).encode()


def parse(*lines):
    return parse_schedule(text_lines(detail(*lines)))


class ScheduleTextTests(unittest.TestCase):
    def test_reads_stated_periods_and_ignores_other_dates(self):
        read = parse(
            "■ 모집공고일: 2026. 12. 21.(월)", "■ 접수일", "○ 인터넷 접수: 2027. 1. 11.(월) 10:00 ~ 1. 13.(수) 17:00",
            "○ 방문 접수: 2027. 1. 12.(화) ~ 1. 13.(수) 10:00 ~ 17:00",
            "■ 심사대상자 서류제출기간: 2027.02.01.(월) ~ 2027.02.03.(수) (등기우편 접수)", "■ 당첨자발표: 2027.05.28.(금)",
        )
        self.assertEqual(read["windows"], [{"scope": None, "start": "2027-01-11T10:00", "deadline": "2027-01-13T17:00"}])
        self.assertEqual(read["note"], "방문 접수는 2027-01-12 10:00 ~ 2027-01-13 17:00")
        for line, start, end in (
            ("■ 인터넷 청약접수 : 2026.12.14.( 월 ) 10 시 ~ 2026.12.16.( 수 ) 17 시", "2026-12-14T10:00", "2026-12-16T17:00"),
            ("■ 접수기간 : 2026.12.21.(월) ~ 2027.01.04.(월)", "2026-12-21", "2027-01-04"),
            ("■ 접수기간 : 2026.12.21.(월) 오전 9시 ~ 오후 5시 30분", "2026-12-21T09:00", "2026-12-21T17:30"),
            ("■ 접수기간 : 2027.1.4. 오전 12시 ~ 2027.1.6. 오후 12시", "2027-01-04T00:00", "2027-01-06T12:00"),
        ):
            window, = parse(line, "○ 방문접수 불가, 모집 마감일(2027.01.04.) 소인 분까지 유효")["windows"]
            self.assertEqual((window["start"], window["deadline"]), (start, end))

    def test_keeps_ranks_apart(self):
        read = parse(
            "■ 청약신청 일정(인터넷 및 방문)", "○ [1 순위 ] 2027. 1. 14.(목) 10:00 ~ 2027. 1. 15.(금) 17:00 (12:00 ~ 13:00 점심시간 제외)",
            "○ [3·4순위] 2027. 1. 19.(화) 10:00 ~ 17:00", "※ 초과할 경우, 후순위 신청 접수를 진행하지 않습니다.",
            "- 1순위 청약접수 결과 및 2순위 신청가능여부: 2027. 1. 18.(월) 오전 9시 이후",
        )
        self.assertEqual([(stage["scope"], stage["deadline"]) for stage in read["windows"]],
                         [("1순위", "2027-01-15T17:00"), ("3·4순위", "2027-01-19T17:00")])
        self.assertIn("후순위", read["note"])

    def test_refuses_contradictory_or_ambiguous_periods(self):
        for lines in (
            ("○ 신청기간 : 2026. 11. 30.(월) ~ 2025. 12. 04.(금)",),
            ("■ 접수기간 : 2026. 12. 21.(화) ~ 2026. 12. 22.(화)",),
            ("■ 접수기간 : 2026. 12. 28.(월) ~ 1. 4.",),
            ("■ 접수기간 : 2026. 13. 28. ~ 2027. 1. 4.",),
            ("■ 접수기간 : 2026. 12. 28.(월) 까지",),
            ("■ 접수일", "○ 일반공급 접수: 2027. 1. 11. ~ 1. 13.", "○ 특별공급 접수: 2027. 1. 4. ~ 1. 5."),
            ("■ 당첨자발표: 2027.05.28.(금)",),
        ):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                parse(*lines)

    def test_quotes_eligibility_supply_and_how_to_apply(self):
        read = parse_details(text_lines(detail(
            "■ 모집공고일 : 2026.12.14.(월)", "■ 공급호수 : 2개소 4세대", "○ 단지 및 공급호수 등 자세한 사항은 공고문을 확인하여 주시기 바랍니다.",
            "■ 신청자격 : 신혼부부 또는 한부모가족", "※ 단, 다른 시 거주자 신청가능", "○ 세부 자격요건 공고문 14p~19p 등 참고",
            "■ 접수기간 : 2026.12.21.(월) ~ 2027.01.04.(월)", "○ 등기우편접수 : (00000) 담당자 앞",
            "○ 방문접수 및 일반우편 불가, 모집 마감일(2027.01.04.) 소인 분까지 유효",
            "■ 서류제출기간: 2027.02.01.(월) ~ 2027.02.03.(수) (등기우편 접수)", "○ 방문 접수 불가", "■ 당첨자 발표 : 2027.03.15.(월)")))
        self.assertEqual(read, {
            "eligibility": ["신혼부부 또는 한부모가족", "※ 단, 다른 시 거주자 신청가능"], "supply": "2개소 4세대",
            "channels": ["등기우편"], "channel_notes": ["방문접수 및 일반우편 불가, 모집 마감일(2027.01.04.) 소인 분까지 유효"]})
        for line, channels in (("■ 청약신청 일정(인터넷 및 방문)", ["인터넷", "방문"]), ("○ [인터넷청약] 2027. 1. 4.(월) 10:00 ~ 17:00", ["인터넷"]),
                               ("○ 신청방법 : 거주지 동 주민센터 접수", ["거주지 동 주민센터 접수"]),
                               ("○ 청약신청 접수는 인터넷으로만 진행하오니 유의하시기 바랍니다.", []),
                               ("■ 인터넷 청약자 서류제출기간 : 2026.12.24.(목)까지", [])):
            self.assertEqual(parse_details(text_lines(detail(line)))["channels"], channels)
        empty = {"eligibility": [], "supply": None, "channels": [], "channel_notes": []}
        self.assertEqual(parse_details(text_lines(detail("■ 신청자격: 입주자모집 공고문 참조"))), empty)
        self.assertEqual(parse_details(["신청자격", "머리말"]), empty)
        last = parse_details(text_lines(detail("■ 신청자격", "○ 무주택 청년", "※ 문의사항 : 콜센터", "목록", "대표전화")))
        self.assertEqual(last["eligibility"], ["무주택 청년"])
        visit = "[방문청약] 2027. 1. 4.(월) 10:00 ~ 2027. 1. 6.(수) 17:00 (12:00 ~ 13:00 점심시간 제외)"
        visit_details = parse_details(text_lines(detail("■ 청약신청 일정(인터넷 및 방문)", f"○ {visit}")))
        self.assertEqual(visit_details["channels"], ["인터넷", "방문"])
        self.assertEqual(visit_details["channel_notes"], [visit])

    def test_links_follow_the_row_and_pages_must_match_the_notice(self):
        links = detail_links(listing(row(1, 700), row(2, 699)))
        self.assertEqual((links["700"], links["699"]), (VIEW.format(1), VIEW.format(2)))
        lines = text_lines(detail("■ 접수일"))
        self.assertTrue(is_same_notice(lines, TITLE, "2026-12-21"))
        self.assertFalse(is_same_notice(lines, TITLE, "2026-12-2"))
        self.assertFalse(is_same_notice(lines, "다른 공고", "2026-12-21"))
        self.assertTrue(is_same_notice(text_lines(detail("■ 모집공고일: 2026.12.21.", posted="2026-12-18")),
                                       TITLE, "2026-12-21"))
        other = text_lines(detail(f"참고: {TITLE} (2026.12.21.)", title="다른 공고", posted="2026-12-18"))
        self.assertFalse(is_same_notice(other, TITLE, "2026-12-21"))
        wrong_day = text_lines(detail("관련 공고일은 2026.12.21.", posted="2026-12-18"))
        self.assertFalse(is_same_notice(wrong_day, TITLE, "2026-12-21"))


class ScheduleCollectionTests(unittest.TestCase):
    def test_daily_run_updates_keeps_and_skips_schedules(self):
        with TemporaryDirectory() as folder:
            root, data = Path(folder), Path(folder, "data")
            (root / "config").mkdir()
            (root / "config/collection.ini").write_text(
                "[collection]\nsources=sh_portal\nregions=서울\n[period]\nlookback_days=45\n", encoding="utf-8")
            pages = {LIST.replace("cp=1", "cp=2"): listing(row(9, 1, "지난 모집", "2026-10-01"))}

            def fetch(address, _):
                if isinstance(pages[address], Exception):
                    raise pages[address]
                return pages[address], "utf-8"

            def run(day):
                now = datetime(*day, 7, 30, tzinfo=KST)
                output = io.StringIO()
                with patch("pdis.public_pdf.PublicWebSession.fetch", side_effect=fetch) as calls, \
                        patch("pdis.batch.datetime") as clock, patch("pdis.sh_schedule.sleep"), redirect_stdout(output):
                    clock.now.return_value = now
                    code = main(root, [])
                payload = json.loads((data / f"reports/{date(*day)}_공고요약.json").read_bytes())
                views = [call.args[0] for call in calls.call_args_list if "/view?" in call.args[0]]
                return code, payload["notices"], views, output.getvalue()

            pages[LIST] = listing(row(1, 700))
            pages[VIEW.format(1)] = detail("■ 접수기간 : 2027. 1. 4.(월) ~ 2027. 1. 6.(수)", "■ 신청자격 : 무주택 청년")
            code, (notice,), views, _ = run((2026, 12, 30))
            self.assertEqual((code, notice["application"]["deadline"], notice["application_status"], len(views)),
                             (0, "2027-01-06", "접수 예정", 1))

            self.assertEqual(notice["notice_details"]["eligibility"], ["무주택 청년"])

            # A hand-made review must not hide a later extension on the page.
            evidence = load_schedules(data)["700"]["evidence"]
            (data / "official_notice_reviews.json").write_text(json.dumps({"sh_portal": {"700": {
                "official_url": notice["official_url"], "application_window": {
                    "start": "2027-01-04", "deadline": "2027-01-06", "note": "우편 접수", "evidence": evidence}}}}), encoding="utf-8")
            self.assertEqual(run((2026, 12, 30))[1][0]["application"]["note"], "우편 접수")
            pages[LIST] = listing(row(1, 701, "새 입주자 모집공고"), row(2, 700))
            pages[VIEW.format(1)] = detail("■ 접수기간 : 2027. 1. 4.(월) ~ 2025. 1. 6.(월)", title="새 입주자 모집공고")
            pages[VIEW.format(2)] = detail("■ 접수기간 : 2027. 1. 4.(월) ~ 2027. 1. 8.(금)")
            code, notices, views, output = run((2026, 12, 31))
            found = {item["external_id"]: item["application"] for item in notices}
            self.assertEqual((code, found["700"]["deadline"], found["701"]["deadline"], len(views)), (0, "2027-01-08", None, 2))
            self.assertNotIn("note", found["700"])
            self.assertIn("미확인", output)

            # A failed or mismatched page keeps the last verified schedule and is reported.
            for broken in (ValueError("공개 경로가 HTTP 500을 반환했습니다"), detail("■ 접수기간 : 2027. 2. 1. ~ 2027. 2. 2.", title="다른 공고")):
                pages[VIEW.format(2)] = broken
                code, notices, _, output = run((2027, 1, 1))
                found = {item["external_id"]: item["application"] for item in notices}
                self.assertEqual((code, found["700"]["deadline"]), (2, "2027-01-08"))
                self.assertIn("조회 2건 · 실패 1건", output)

            # Closed notices are not requested again.
            code, notices, views, _ = run((2027, 1, 9))
            self.assertEqual((code, views), (0, [VIEW.format(1)]))
            self.assertEqual({item["external_id"]: item["application_status"] for item in notices}["700"], "마감")

            # A retitled notice drops the old schedule until its page is read again.
            pages[LIST] = listing(row(2, 700, "[정정공고] 장기전세 입주자 모집공고"))
            code, notices, _, _ = run((2027, 1, 9))
            notice = next(item for item in notices if item["external_id"] == "700")
            self.assertEqual((code, notice["application"]["deadline"]), (2, None))
            self.assertNotIn("notice_details", notice)

            pages[LIST] = listing(row(2, 700))
            pages[VIEW.format(2)] = detail(
                "■ 청약신청 일정", "○ [1순위] 2027. 1. 7.(목) 10:00 ~ 2027. 1. 8.(금) 17:00", "○ [2순위] 2027. 1. 11.(월) 10:00 ~ 17:00")
            schedules = load_schedules(data)
            del schedules["700"]
            (data / "sh_schedules.json").write_text(json.dumps(schedules), encoding="utf-8")
            code, notices, _, _ = run((2027, 1, 9))
            notice = next(item for item in notices if item["external_id"] == "700")
            self.assertEqual((code, notice["application_status"], notice["application"]["deadline"]), (0, "순위별 접수 기간", None))
            self.assertEqual([stage["scope"] for stage in notice["application"]["stages"]], ["1순위", "2순위"])
            for day, shown, hidden in (("2027-01-08", "1순위 1월 8일 17:00", "/view?seq=2&amp;cp"), ("2027-01-09", "2순위 1월 11일 17:00", "1순위")):
                page = report_html({"date": day, "notices": [notice]}, None, None, [], datetime(2027, 1, 9, 8, tzinfo=KST))
                self.assertIn(shown, page)
                self.assertNotIn(hidden, page)
                self.assertIn("상세 확인", page)


if __name__ == "__main__":
    unittest.main()
