import csv
import io
import json
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pdis.batch import main
from pdis.housing.cost_comparison import RENT_COLUMNS, SALE_COLUMNS
from pdis.housing.listing_conditions import evaluate_conditions
from pdis.housing.manual_listings import COLUMNS
from pdis.storage.database import open_database

DISTRICT = "경기도 광명시 표본동"
LISTING = dict(zip(COLUMNS, ("a", DISTRICT, "표본아파트", "1-1", "2015", "60.00",
                             "150000000", "850001", "2026-09-24", "2026-09-30", "https://example.test/list/1")))


class ManualListingsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        config = self.root / "config"
        config.mkdir()
        (config / "collection.ini").write_text("[collection]\nsources=lh\nregions=경기\n", encoding="utf-8")
        self.data = self.root / "data"
        self.folder = self.data / "market_samples"
        self.folder.mkdir(parents=True)

    def command(self, *args, status=0):
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            self.assertEqual(main(self.root, list(args)), status, error.getvalue())
        return json.loads(output.getvalue()) if status == 0 else error.getvalue()

    def listing_csv(self, name, *rows):
        with (self.root / name).open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return name

    def market_csv(self, name, columns, rows, start, kind):
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        for text in (f"계약일자 : {start} ~ 2026-09-30", f"실거래구분 : 아파트({kind})",
                     "시도 : 경기도", "시군구 : 광명시", "읍면동 : 표본동", "면적 : 전체", "금액선택 : 전체"):
            writer.writerow([text])
        records = csv.DictWriter(stream, fieldnames=sorted(columns))
        records.writeheader()
        records.writerows(rows)
        return self.store_sample(name, stream.getvalue())

    def store_sample(self, name, text):
        content = text.encode("utf-8")
        (self.folder / name).write_bytes(content)
        return {"file": name, "sha256": sha256(content).hexdigest()}

    def publication_review(self, month, published_on):
        return self.store_sample(f"publication-{month}.json", json.dumps({
            "complex": {"name": "표본아파트", "legal_address": DISTRICT + " 1-1"},
            "web_publication": {"occurrence_month": month, "published_on": published_on,
                                "official_url": "https://www.k-apt.go.kr/cmmn/introMmentPop.do"},
        }))

    def sample(self):
        unit = {"NO": "1", "시군구": DISTRICT, "번지": "1-1", "단지명": "표본아파트", "전용면적(㎡)": "60",
                "계약년월": "202609", "계약일": "20", "층": "3", "건축년도": "2015"}
        rents = self.market_csv("rent.csv", RENT_COLUMNS, [
            {**unit, "전월세구분": "월세", "보증금(만원)": "15,000", "월세금(만원)": "85",
             "계약구분": "신규", "주택유형": "아파트"},
        ], "2026-08-01", "전월세")
        sale = {**unit, "거래금액(만원)": "40,000", "해제사유발생일": "-", "거래유형": "중개거래",
                "매수자": "개인", "매도자": "개인", "동": "101동"}
        other = {**sale, "단지명": "같은동 다른아파트", "번지": "2"}
        exports = [
            self.market_csv("sale.csv", SALE_COLUMNS, [sale, {**sale, "계약일": "21"}], "2026-03-01", "매매"),
            self.market_csv("narrow.csv", SALE_COLUMNS, [other, {**other, "계약일": "21"}], "2026-09-01", "매매"),
        ]
        for export, record in zip(exports, (sale, other), strict=True):
            export["complex_scope"] = dict(zip(("complex_name", "legal_district", "lot", "build_year"),
                                              (record["단지명"], DISTRICT, record["번지"], "2015"), strict=True))
        fee = self.store_sample("kapt.csv", "공용관리비\t1\t1000\n개별사용료\t1\t2000\n장기수선충당금 월부과액\t1\t100\n")
        manifest = {"rent_exports": [rents], "sale_exports": exports, "reviewed_complexes": [
            {"kapt_csv": fee, "rent_name": "표본아파트", "rent_legal_district": DISTRICT, "lot": "1-1",
             "approval_year": "2015", "kapt_name": "표본아파트", "kapt_address": DISTRICT + " 1-1",
             "management_month": "2026-09", "publication_review": self.publication_review("2026-09", "2026-09-30"),
             "area_basis": "주거전용면적 기준", "amounts": [
                 {"area_m2": "60", "common_krw": 60000, "usage_krw": 120000, "long_term_reserve_krw": 6000,
                  "published_total_krw": 186000}]}]}
        (self.folder / "sample.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return "data/market_samples/sample.json"

    def test_import_preserves_history_and_city_query_is_repeatable(self):
        path = self.listing_csv("list.csv", LISTING, {**LISTING, "listing_id": "b", "district": "경기도 부천시 원미구 표본동"})
        self.assertEqual(self.command("--import-listings", path)["added_count"], 2)
        replacement = self.listing_csv("new.csv", {**LISTING, "checked_on": "2026-10-01", "deposit_krw": ""})
        self.assertEqual(self.command("--import-listings", replacement)["added_count"], 1)
        self.assertEqual(self.command("--import-listings", path)["unchanged_count"], 2)
        result = self.command("--listings", "--listing-city", "광명")
        self.assertEqual(result, self.command("--listings", "--listing-city", "광명시"))
        listing, = result["listings"]
        self.assertIsNone(listing["deposit_krw"])
        self.assertEqual(listing["sale_reference"]["state"], "unconfirmed")
        self.assertEqual(listing["source_evidence"]["row_number"], 2)
        with closing(open_database(self.data)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM manual_listing_observation").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT count(*) FROM raw_artifact").fetchone()[0], 2)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_empty_and_invalid_imports_keep_last_result(self):
        self.command("--import-listings", self.listing_csv("valid.csv", LISTING))
        before = self.command("--listings")
        self.assertEqual(self.command("--import-listings", self.listing_csv("empty.csv"))["status"], "empty")
        invalid = self.listing_csv("invalid.csv", {**LISTING, "listing_id": "other"},
                                   {**LISTING, "checked_on": "2026-02-30"})
        self.assertIn("CSV 3행", self.command("--import-listings", invalid, status=1))
        self.assertEqual(self.command("--listings"), before)

    def test_comparison_requires_identical_area_month_and_explicit_sale_scope(self):
        review = self.sample()
        self.command("--import-listings", self.listing_csv("list.csv", LISTING,
                     {**LISTING, "listing_id": "different", "complex_name": "같은동 다른아파트", "lot": "2"},
                     {**LISTING, "listing_id": "future", "checked_on": "2026-10-01"}))
        result = {item["listing_id"]: item for item in self.command("--listings", "--market-sample", review)["listings"]}
        self.assertEqual(result["a"]["monthly_cost"]["rent_plus_management_krw"], 1_036_001)
        self.assertEqual(result["a"]["sale_reference"]["deposit_to_price_percent"], 37.5)
        self.assertEqual(result["a"]["rent_reference"]["transactions"][0]["monthly_rent_krw"], 850000)
        self.assertEqual(result["a"]["management_fee"]["month_basis"], "checked_month")
        self.assertEqual(result["a"]["conditions"]["deposit_to_price"]["grade"], "최우선")
        self.assertEqual(result["future"]["management_fee"]["month_basis"], "latest_published_month")
        self.assertEqual(result["future"]["monthly_cost"]["management_month"], "2026-09")
        self.assertEqual(result["future"]["monthly_cost"]["rent_plus_management_krw"], 1_036_001)
        self.assertEqual(result["different"]["sale_reference"]["reason"], "sale_period_unconfirmed")
        self.assertEqual(result["different"]["rent_reference"]["state"], "unconfirmed")
        path = self.folder / "sample.json"
        manifest = json.loads(path.read_bytes())
        manifest["sale_exports"][0].pop("complex_scope")
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        rows = self.command("--listings", "--market-sample", review)["listings"]
        row = next(item for item in rows if item["listing_id"] == "a")
        self.assertEqual(row["sale_reference"]["state"], "unconfirmed")

    def test_management_fee_older_than_three_months_stays_unconfirmed(self):
        review = self.sample()
        self.command("--import-listings", self.listing_csv("list.csv", {**LISTING, "checked_on": "2026-12-28"}))
        row, = self.command("--listings", "--market-sample", review)["listings"]
        self.assertEqual(row["monthly_cost"]["management_month"], "2026-09")
        path = self.folder / "sample.json"
        manifest = json.loads(path.read_bytes())
        manifest["reviewed_complexes"][0]["management_month"] = "2026-08"
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        row, = self.command("--listings", "--market-sample", review)["listings"]
        self.assertEqual(row["management_fee"]["reason"], "management_month_unconfirmed")
        self.assertIsNone(row["monthly_cost"]["rent_plus_management_krw"])

    def test_management_uses_only_publications_on_or_before_check_date(self):
        review = self.sample()
        path = self.folder / "sample.json"
        manifest = json.loads(path.read_bytes())
        september, = manifest["reviewed_complexes"]
        september["publication_review"] = self.publication_review("2026-09", "2026-10-30")
        august = {**september, "management_month": "2026-08",
                  "publication_review": self.publication_review("2026-08", "2026-09-29")}
        manifest["reviewed_complexes"].append(august)
        self.command("--import-listings", self.listing_csv("list.csv", *(
            {**LISTING, "listing_id": label, "checked_on": day} for label, day in (
                ("before-all", "2026-09-28"), ("before", "2026-10-29"), ("on", "2026-10-30"),
                ("after", "2026-10-31"))
        )))

        def rows():
            path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            return {item["listing_id"]: item for item in self.command("--listings", "--market-sample", review)["listings"]}

        result = rows()
        self.assertEqual(result["before-all"]["management_fee"]["reason"], "management_publication_unconfirmed")
        self.assertIsNone(result["before-all"]["monthly_cost"]["rent_plus_management_krw"])
        self.assertEqual(result["before"]["monthly_cost"]["management_month"], "2026-08")
        for label in ("on", "after"):
            fee = result[label]["management_fee"]["reference"]
            self.assertEqual(fee["month"], "2026-09")
            self.assertEqual(fee["publication"]["published_on"], "2026-10-30")
            self.assertEqual(fee["publication"]["sha256"], september["publication_review"]["sha256"])
            self.assertEqual(result[label]["monthly_cost"]["rent_plus_management_krw"], 1_036_001)

        manifest["reviewed_complexes"].remove(august)
        wrong_month = self.publication_review("2026-10", "2026-10-30")
        valid = september.pop("publication_review")
        for evidence in (None, wrong_month):
            with self.subTest(evidence=evidence):
                september["publication_review"] = evidence
                row = rows()["after"]
                self.assertEqual(row["management_fee"]["state"], "unconfirmed")
                self.assertIsNone(row["monthly_cost"]["rent_plus_management_krw"])
        for evidence in ({**valid, "sha256": "0" * 64}, {**valid, "file": "missing.json"}):
            september["publication_review"] = evidence
            path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            self.assertIn("공개 근거 파일", self.command("--listings", "--market-sample", review, status=1))

    def test_management_fee_is_usable_from_the_day_it_was_observed(self):
        review = self.sample()
        path = self.folder / "sample.json"
        manifest = json.loads(path.read_bytes())
        entry, = manifest["reviewed_complexes"]
        published = entry.pop("publication_review")
        self.command("--import-listings", self.listing_csv("list.csv", *(
            {**LISTING, "listing_id": day, "checked_on": day} for day in ("2026-11-09", "2026-11-10", "2026-11-20"))))

        def available():
            path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            rows = self.command("--listings", "--market-sample", review)["listings"]
            return {row["listing_id"]: (row["management_fee"]["reference"] or {}).get("publication", {}).get("basis")
                    for row in rows}

        def observed(day, month="2026-09", digest=entry["kapt_csv"]["sha256"], name="표본아파트", **extra):
            return self.store_sample("observed.json", json.dumps({
                "observed_on_kst": day, "complex": {"name": name, "legal_address": DISTRICT + " 1-1"},
                "months": [{"occurrence_month": month, "web": {"evidence": {"sha256": digest}}}], **extra}))

        nothing = dict.fromkeys(("2026-11-09", "2026-11-10", "2026-11-20"))
        manifest["reviewed_on"] = entry["observed_on"] = "2026-11-01"
        self.assertEqual(available(), nothing)
        entry["publication_review"] = observed("2026-11-10")
        self.assertEqual(available(), {**nothing, "2026-11-10": "observed_on", "2026-11-20": "observed_on"})
        for unrelated in ({"digest": "0" * 64}, {"month": "2026-08"}, {"name": "다른아파트"}, {"months": None}):
            with self.subTest(unrelated=unrelated):
                entry["publication_review"] = observed("2026-11-01", **unrelated)
                self.assertEqual(available(), nothing)
        for day in ("2026-08-31", "11월 1일"):
            entry["publication_review"] = observed(day)
            self.assertEqual(available(), nothing)
        entry["publication_review"] = published
        self.assertEqual(set(available().values()), {"published_on"})

    def test_cancelled_listing_is_reported_on_import_and_can_be_restored(self):
        right = self.listing_csv("right.csv", LISTING)
        typo = self.listing_csv("typo.csv", {**LISTING, "deposit_krw": "1500000000"})
        for path in (right, typo):
            self.command("--import-listings", path)
        self.command("--cancel-listing", "a", "2026-09-30")
        result = self.command("--import-listings", right)
        self.assertEqual((result["added_count"], result["unchanged_count"]), (0, 0))
        self.assertEqual(result["skipped_cancelled"], [{"listing_id": "a", "checked_on": "2026-09-30"}])
        self.assertEqual(self.command("--listings")["count"], 0)
        restored = self.command("--restore-listing", "a", "2026-09-30")
        self.assertEqual((restored["restored_count"], restored["current"]["deposit_krw"]), (2, 1_500_000_000))
        self.assertEqual(self.command("--import-listings", right)["added_count"], 1)
        row, = self.command("--listings")["listings"]
        self.assertEqual(row["deposit_krw"], 150_000_000)
        self.assertIn("복원할 매물 기록이 없습니다", self.command("--restore-listing", "a", "2026-09-30", status=1))

    def test_rent_reference_separates_no_transactions_from_an_unsearched_period(self):
        review = self.sample()
        self.command("--import-listings", self.listing_csv("list.csv", LISTING,
                     {**LISTING, "listing_id": "other-area", "exclusive_area_m2": "84"}))
        rows = {row["listing_id"]: row["rent_reference"]
                for row in self.command("--listings", "--market-sample", review)["listings"]}
        self.assertEqual((rows["a"]["state"], rows["a"]["period"]["fully_searched"]), ("reference", False))
        self.assertEqual(rows["other-area"]["state"], "unconfirmed")
        path = self.folder / "sample.json"
        manifest = json.loads(path.read_bytes())
        text = (self.folder / "rent.csv").read_text(encoding="utf-8").replace("2026-08-01 ~", "2026-07-01 ~")
        manifest["rent_exports"] = [self.store_sample("rent.csv", text)]
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        rows = {row["listing_id"]: row["rent_reference"]
                for row in self.command("--listings", "--market-sample", review)["listings"]}
        self.assertTrue(rows["a"]["period"]["fully_searched"])
        self.assertEqual(rows["other-area"]["state"], "no_transactions")

    def test_same_day_corrections_show_the_last_registration_and_can_be_cancelled(self):
        first = self.listing_csv("first.csv", LISTING)
        second = self.listing_csv("second.csv", {**LISTING, "deposit_krw": "180000000"})

        def deposits():
            return [row["deposit_krw"] for row in self.command("--listings")["listings"]]

        self.assertEqual(self.command("--import-listings", first)["corrected"], [])
        for path, amount in ((second, 180_000_000), (first, 150_000_000)):
            result = self.command("--import-listings", path)
            self.assertEqual(result["corrected"], [{"listing_id": "a", "checked_on": "2026-09-30"}])
            self.assertEqual(self.command("--import-listings", path)["added_count"], 0)
            self.assertEqual(deposits(), [amount])
        older = self.listing_csv("older.csv", {**LISTING, "checked_on": "2026-09-25", "deposit_krw": "170000000"})
        self.command("--import-listings", older)
        self.assertEqual(self.command("--cancel-listing", "a", "2026-09-30")["cancelled_count"], 3)
        self.assertEqual(deposits(), [170_000_000])
        repacked = self.listing_csv("repacked.csv", {**LISTING, "deposit_krw": "180,000,000"})
        for path in (first, second, repacked):
            self.assertEqual(self.command("--import-listings", path)["added_count"], 0)
            self.assertEqual(deposits(), [170_000_000])
        self.assertIn("취소할 매물 기록이 없습니다", self.command("--cancel-listing", "a", "2026-09-30", status=1))
        with closing(open_database(self.data)) as db:
            counts = db.execute("SELECT count(*), sum(cancelled) FROM manual_listing_observation").fetchone()
            self.assertEqual(tuple(counts), (4, 3))
        corrected = self.listing_csv("corrected.csv", {**LISTING, "deposit_krw": "160000000"})
        self.assertEqual(self.command("--import-listings", corrected)["added_count"], 1)
        self.assertEqual(self.command("--import-listings", second)["added_count"], 0)
        self.assertEqual(deposits(), [160_000_000])

    def test_import_rejects_future_dates_and_conflicting_rows_but_accepts_excel_files(self):
        future = self.listing_csv("future.csv", {**LISTING, "posted_on": "", "checked_on": "2999-01-01"})
        self.assertIn("오늘 이후", self.command("--import-listings", future, status=1))
        conflict = self.listing_csv("conflict.csv", LISTING, {**LISTING, "deposit_krw": "1"})
        self.assertIn("CSV 3행 | 2행과", self.command("--import-listings", conflict, status=1))
        self.assertEqual(self.command("--listings")["count"], 0)
        text = (self.root / self.listing_csv("excel.csv", LISTING)).read_text(encoding="utf-8-sig")
        (self.root / "excel.csv").write_bytes((text + "," * (len(COLUMNS) - 1) + "\n").encode("cp949"))
        self.assertEqual(self.command("--import-listings", "excel.csv")["added_count"], 1)
        (self.root / "excel.csv").write_bytes(b"\xff\xff\xff")
        self.assertIn("CSV UTF-8", self.command("--import-listings", "excel.csv", status=1))

    def test_conditions_use_exact_boundaries_and_never_confirm_suitability(self):
        def conditions(area, deposit, price):
            return evaluate_conditions({"exclusive_area_m2": area, "deposit_krw": deposit},
                                       {"minimum_reference_price_krw": price})

        for deposit, grade in ((65_000, "최우선"), (65_001, "우선 검토"), (70_000, "우선 검토"), (70_001, "주의"),
                               (75_000, "주의"), (75_001, "비추천")):
            self.assertEqual(conditions("59", deposit, 100_000)["deposit_to_price"]["grade"], grade)
        for area, deposit, states, suitability in (
            ("33.07", 200_000_000, ("met", "met"), "미확인"), ("33.06", 200_000_000, ("not_met", "met"), "부적합"),
            ("59", 200_000_001, ("met", "not_met"), "부적합"), (None, None, ("unconfirmed", "unconfirmed"), "미확인"),
        ):
            result = conditions(area, deposit, None)
            self.assertEqual((result["exclusive_area"]["state"], result["deposit"]["state"]), states)
            self.assertEqual(result["suitability"], suitability)
            self.assertIsNone(result["deposit_to_price"]["grade"])
