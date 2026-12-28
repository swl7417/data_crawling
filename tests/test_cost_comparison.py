import csv
import io
import json
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pdis.batch import main
from pdis.housing.cost_comparison import (
    RENT_COLUMNS, SALE_COLUMNS, compare_transaction, export_coverage, identity, period_covered, sale_reference,
)
from pdis.storage.database import open_database

LEASE = {"NO": "1", "시군구": "표본도 표본시 가동", "번지": "10-1", "단지명": "표본단지", "전용면적(㎡)": "59.9800",
         "계약년월": "202609", "계약일": "30", "층": "5", "건축년도": "2015", "전월세구분": "월세",
         "보증금(만원)": "40,000", "월세금(만원)": "10", "계약구분": "신규", "주택유형": "아파트"}
SALE = {**{key: LEASE[key] for key in ("시군구", "번지", "단지명", "전용면적(㎡)", "건축년도")},
        "NO": "1", "계약년월": "202608", "계약일": "1", "층": "5", "동": "101동", "거래금액(만원)": "80,000",
        "해제사유발생일": "-", "거래유형": "중개거래", "매수자": "개인", "매도자": "개인"}
FEE = {"area_m2": "59.98", "common_krw": 59980, "usage_krw": 119960, "long_term_reserve_krw": 5998,
       "published_total_krw": 185938}


def molit_csv(rows, columns, kind, period, area="전체"):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
    for line in ("검색조건", f"계약일자 : {period}", f"실거래구분 : 아파트({kind})", "시도 : 표본도",
                 "시군구 : 표본시", "읍면동 : 가동", f"면적 : {area}", "금액선택 : 전체"):
        writer.writerow([line])
    writer.writerow(sorted(columns))
    writer.writerows([row[key] for key in sorted(columns)] for row in rows)
    return stream.getvalue().encode("cp949")


class CostComparisonTests(unittest.TestCase):
    def test_sale_reference_uses_distinct_local_brokered_sales_at_the_exact_area(self):
        lease = {"단지명": "표본 단지", "시군구": "표본시 가동", "번지": "10-1", "건축년도": "2015", "전용면적(㎡)": "59.9800"}
        sale = {**lease, "전용면적(㎡)": "59.98", "계약년월": "202603", "계약일": "30", "층": "5", "동": "101동",
                "NO": "1", "거래금액(만원)": "80,000", "해제사유발생일": "-", "거래유형": "중개거래",
                "매수자": "개인", "매도자": "개인"}
        excluded = [
            {**sale, "NO": "2"},
            {**sale, "계약일": "29"},
            {**sale, "계약년월": "202610"},
            {**sale, "해제사유발생일": "26.04.02"},
            {**sale, "전용면적(㎡)": "59.99"},
            {**sale, "거래유형": "직거래"},
        ]
        evidence = {"official_url": "https://example.test"}
        coverage = [(("표본시", "가동"), date(2025, 9, 1), date(2026, 9, 30))]
        sales = [(item, evidence) for item in [sale, *excluded]]
        result = sale_reference(lease, date(2026, 9, 30), 400_000_000, sales, coverage=coverage)
        self.assertEqual(result["state"], "unconfirmed")
        self.assertEqual(len(result["sales"]), 1)
        self.assertIsNone(result["deposit_to_price_percent"])
        older = {**sale, "NO": "4", "계약년월": "202509", "거래금액(만원)": "75,000"}
        outside = {**older, "NO": "5", "계약일": "29"}
        extended = sale_reference(lease, date(2026, 9, 30), 400_000_000,
                                  [*sales, (older, evidence), (outside, evidence)], extend_lookback=True, coverage=coverage)
        self.assertEqual(extended["period"]["start"], "2025-09-30")
        self.assertEqual([entry["contract_date"] for entry in extended["sales"]],
                         ["2025-09-30", "2026-03-29", "2026-03-30"])
        self.assertEqual(extended["minimum_reference_price_krw"], 750_000_000)
        still_missing = sale_reference(lease, date(2026, 9, 30), 400_000_000, sales[:1], extend_lookback=True,
                                       coverage=coverage)
        self.assertEqual(still_missing["state"], "unconfirmed")
        self.assertEqual(still_missing["period"]["start"], "2025-09-30")
        sales.append(({**sale, "NO": "3", "계약일": "31", "거래금액(만원)": "90,000"}, evidence))
        result = sale_reference(lease, date(2026, 9, 30), 400_000_000, [*sales, (older, evidence)], extend_lookback=True,
                                coverage=coverage)
        self.assertEqual(result["state"], "reference")
        self.assertEqual(result["period"]["start"], "2026-03-30")
        self.assertEqual(result["minimum_reference_price_krw"], 800_000_000)
        self.assertEqual(result["deposit_to_price_percent"], 50.0)

    def test_join_requires_a_single_complex_exact_area_and_month(self):
        row = {"NO": "1", "시군구": "표본시 가동", "번지": "10-1", "단지명": "표본단지",
               "전월세구분": "전세", "전용면적(㎡)": "59.9800", "계약년월": "202609",
               "계약일": "1", "보증금(만원)": "30,000", "월세금(만원)": "0", "층": "5",
               "건축년도": "2015", "계약구분": ""}
        fee = {"area_m2": "59.98", "published_total_krw": 200000}
        candidate = {"identity": identity("표본 단지", "표본시 가동", "10-1", "2015"),
                     "management_month": "2026-09", "area_basis": "주거전용면적 기준", "amounts": [fee],
                     "kapt_name": "표본 단지", "kapt_address": "표본시 가동 10-1", "approval_year": "2015",
                     "source": {"official_url": "https://example.test"}}
        result = compare_transaction(row, {}, [candidate])
        self.assertEqual((result["deposit_krw"], result["monthly_rent_krw"]), (300_000_000, 0))
        self.assertEqual(result["management_fee"]["reference"]["published_total_krw"], 200000)
        self.assertIsNone(result["management_fee"]["actual_household_krw"])
        self.assertEqual(result["monthly_cost"], {"state": "reference", "rent_plus_management_krw": 200000,
                                                  "reason": None})
        october = {**candidate, "management_month": "2026-10", "amounts": [{**fee, "published_total_krw": 300000}]}
        october_result = compare_transaction({**row, "계약년월": "202610"}, {}, [candidate, october])
        self.assertEqual(october_result["management_fee"]["reference"]["month"], "2026-10")
        self.assertEqual(october_result["monthly_cost"]["rent_plus_management_krw"], 300000)
        monthly = compare_transaction({**row, "월세금(만원)": "130", "전월세구분": "월세"}, {}, [candidate])
        self.assertEqual(monthly["monthly_cost"]["rent_plus_management_krw"], 1_500_000)
        missing_rent = compare_transaction({**row, "월세금(만원)": ""}, {}, [candidate])
        self.assertEqual(missing_rent["monthly_cost"], {"state": "unconfirmed", "rent_plus_management_krw": None,
                                                        "reason": "monthly_rent_unconfirmed"})
        cases = [
            ({"번지": "10"}, [candidate], "complex_unconfirmed"),
            ({}, [candidate, candidate], "complex_ambiguous"),
            ({}, [candidate, {**october, "kapt_address": "다른 주소"}], "complex_ambiguous"),
            ({"전용면적(㎡)": "59.99"}, [candidate], "exclusive_area_fee_unconfirmed"),
            ({"계약년월": "202610"}, [candidate], "management_month_unconfirmed"),
            ({}, [{**candidate, "amounts": [fee, fee]}], "exclusive_area_fee_unconfirmed"),
        ]
        for values, candidates, reason in cases:
            with self.subTest(reason=reason):
                result = compare_transaction({**row, **values}, {}, candidates)
                self.assertEqual(result["management_fee"]["reason"], reason)
                self.assertIsNone(result["management_fee"]["reference"])
                self.assertEqual(result["monthly_cost"], {"state": "unconfirmed", "rent_plus_management_krw": None,
                                                          "reason": reason})

    def test_sale_reference_needs_the_searched_period_to_cover_the_lookback(self):
        sales = [(SALE, {}), ({**SALE, "NO": "2", "계약일": "2"}, {})]
        day = date(2026, 9, 30)
        recent = (("표본도", "표본시", "가동"), date(2026, 3, 1), day)
        history = (("표본도", "표본시", "가동"), date(2025, 9, 1), date(2026, 2, 28))
        cases = [
            ([], "sale_period_unconfirmed"),
            ([(recent[0], date(2026, 3, 31), day)], "sale_period_unconfirmed"),
            ([(recent[0], recent[1], date(2026, 9, 29))], "sale_period_unconfirmed"),
            ([(("표본도", "표본시", "나동"), *recent[1:])], "sale_period_unconfirmed"),
            ([recent], None),
        ]
        for coverage, reason in cases:
            with self.subTest(coverage=coverage):
                result = sale_reference(LEASE, day, 400_000_000, sales, extend_lookback=True, coverage=coverage)
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result["minimum_reference_price_krw"], None if reason else 800_000_000)
        for coverage, start in (([recent], "2026-03-30"), ([recent, history], "2025-09-30")):
            result = sale_reference(LEASE, day, 400_000_000, sales[:1], extend_lookback=True, coverage=coverage)
            self.assertEqual((result["reason"], result["period"]["start"]), ("insufficient_comparable_sales", start))
        gap = (history[0], history[1], date(2026, 2, 27))
        self.assertFalse(period_covered(LEASE["시군구"], date(2025, 9, 30), day, [recent, gap]))

    def test_export_coverage_ignores_exports_with_unknown_or_narrowed_conditions(self):
        period = "2026-03-01 ~ 2026-09-30"
        self.assertEqual(export_coverage(molit_csv([], SALE_COLUMNS, "매매", period), "매매"),
                         (("표본도", "표본시", "가동"), date(2026, 3, 1), date(2026, 9, 30)))
        self.assertIsNone(export_coverage(molit_csv([], SALE_COLUMNS, "매매", period, area="60㎡이하"), "매매"))
        self.assertIsNone(export_coverage(molit_csv([], SALE_COLUMNS, "매매", "미확인"), "매매"))
        self.assertIsNone(export_coverage(molit_csv([], RENT_COLUMNS, "전월세", period), "매매"))


class CompareCostsCommandTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "config").mkdir()
        (self.root / "config" / "collection.ini").write_text("[collection]\nsources=lh\nregions=경기\n", encoding="utf-8")
        self.sample = self.root / "data" / "market_samples" / "sample"
        self.sample.mkdir(parents=True)
        self.output = self.sample / "comparison.json"

    def write_sample(self, leases=(LEASE,), fee=FEE):
        files = {
            "rent.csv": molit_csv(leases, RENT_COLUMNS, "전월세", "2026-09-01 ~ 2026-09-30"),
            "sale.csv": molit_csv([SALE, {**SALE, "NO": "2", "계약일": "2"}], SALE_COLUMNS, "매매", "2026-03-01 ~ 2026-09-30"),
            "kapt.csv": "공용관리비\t1\t1000\n개별사용료\t1\t2000\n장기수선충당금 월부과액\t1\t100\n".encode("cp949"),
        }
        for name, content in files.items():
            (self.sample / name).write_bytes(content)
        refs = {name: {"file": name, "sha256": sha256(content).hexdigest()} for name, content in files.items()}
        manifest = {"reviewed_on": "2026-12-28", "rent_exports": [refs["rent.csv"]], "sale_exports": [refs["sale.csv"]],
                    "reviewed_complexes": [{
                        "rent_name": "표본단지", "rent_legal_district": LEASE["시군구"], "lot": "10-1", "approval_year": "2015",
                        "kapt_name": "표본 단지", "kapt_address": "표본도 표본시 가동 10-1", "management_month": "2026-09",
                        "area_basis": "주거전용면적 기준", "kapt_csv": refs["kapt.csv"], "amounts": [fee]}]}
        (self.sample / "sample.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    def run_command(self):
        errors = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(errors):
            status = main(self.root, ["--compare-costs", "data/market_samples/sample/sample.json"])
        return status, errors.getvalue()

    def raw_count(self):
        with closing(open_database(self.root / "data")) as database:
            return database.execute("SELECT count(*) FROM raw_artifact").fetchone()[0]

    def test_command_replays_the_same_result_without_duplicate_originals(self):
        self.write_sample()
        self.assertEqual(self.run_command(), (0, ""))
        first = self.output.read_bytes()
        self.assertEqual(self.run_command(), (0, ""))
        self.assertEqual(self.output.read_bytes(), first)
        self.assertEqual(self.raw_count(), 3)
        row, = json.loads(first)["transactions"]
        self.assertEqual(row["monthly_cost"]["rent_plus_management_krw"], 285_938)
        self.assertEqual(row["sale_reference"]["deposit_to_price_percent"], 50.0)

    def test_command_keeps_the_last_result_when_an_original_or_reviewed_fee_is_wrong(self):
        self.write_sample()
        self.assertEqual(self.run_command()[0], 0)
        previous = self.output.read_bytes()
        for fee in ({**FEE, "usage_krw": 11996, "published_total_krw": 77974}, {**FEE, "published_total_krw": 18593}):
            self.write_sample(fee=fee)
            status, errors = self.run_command()
            self.assertEqual(status, 1)
            self.assertIn("검토한 관리비가 K-apt CSV와 다릅니다", errors)
            self.assertEqual(self.output.read_bytes(), previous)
        self.write_sample()
        with (self.sample / "sale.csv").open("ab") as stream:
            stream.write(b"changed")
        self.assertEqual(self.run_command()[0], 1)
        self.assertEqual(self.output.read_bytes(), previous)
        self.assertEqual(self.raw_count(), 3)

    def test_command_does_not_borrow_the_searched_period_of_another_complex(self):
        self.write_sample()
        path = self.sample / "sample.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        other = {**SALE, "단지명": "같은동 다른단지", "번지": "2"}
        files = {"long.csv": ([other], "2026-03-01 ~ 2026-09-30"),
                 "short.csv": ([SALE, {**SALE, "NO": "2", "계약일": "2"}], "2026-08-01 ~ 2026-09-30")}
        manifest["sale_exports"] = []
        for name, (rows, period) in files.items():
            content = molit_csv(rows, SALE_COLUMNS, "매매", period)
            (self.sample / name).write_bytes(content)
            manifest["sale_exports"].append({"file": name, "sha256": sha256(content).hexdigest()})
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_command(), (0, ""))
        row, = json.loads(self.output.read_bytes())["transactions"]
        self.assertEqual(row["sale_reference"]["reason"], "sale_period_unconfirmed")
        self.assertIsNone(row["sale_reference"]["deposit_to_price_percent"])

    def test_command_separates_a_normal_empty_export_from_an_unreadable_one(self):
        self.write_sample(leases=())
        self.assertEqual(self.run_command(), (0, ""))
        empty = self.output.read_bytes()
        self.assertEqual(json.loads(empty)["transactions"], [])
        manifest = json.loads((self.sample / "sample.json").read_text(encoding="utf-8"))
        broken = "<html>오류</html>".encode()
        (self.sample / "rent.csv").write_bytes(broken)
        manifest["rent_exports"][0]["sha256"] = sha256(broken).hexdigest()
        (self.sample / "sample.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        status, errors = self.run_command()
        self.assertEqual(status, 1)
        self.assertIn("CSV 열을 확인할 수 없습니다", errors)
        self.assertEqual(self.output.read_bytes(), empty)
