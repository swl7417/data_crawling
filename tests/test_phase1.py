import csv
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from pdis.api_collection import replay_api, run_api
from pdis.cli import main
from pdis.housing.sources import hug
from pdis.housing.sources.public_api import Query, SOURCES, notice_record, parse_page
from pdis.http_api import HttpResponse
from pdis.storage.database import KST, SCHEMA_VERSION, open_database, report


def csv_bytes(rows, encoding="utf-8-sig"):
    content = io.StringIO(newline="")
    writer = csv.writer(content)
    writer.writerow(hug.HEADERS)
    writer.writerows(rows)
    return content.getvalue().encode(encoding)


HUG_ROW = (
    "2026-09-30", "10:00:00", "2026-10-01", "10:00", "2026-10-05", "",
    "", "", "경기도", "부천시", "33.060", "0", "아파트", "", "",
)
QUERY = Query(date(2026, 9, 1), date(2026, 9, 30), page_size=1, max_pages=3)


def as_response(value):
    return HttpResponse(200, json.dumps(value).encode())


def lh_page(page, total, title=None, identifier="0000001001", start="20260901", end="20260930"):
    return as_response([
        {"dsSch": [{"PAGE": str(page), "PG_SZ": "1", "PAN_ST_DT": start, "PAN_ED_DT": end}]},
        {"resHeader": [{"SS_CODE": "Y"}], "dsList": [] if title is None else [{
            "PAN_ID": identifier, "CCR_CNNT_SYS_DS_CD": "02", "PAN_NM": title,
            "PAN_NT_ST_DT": "2026.09.10", "CLSG_DT": "2026.09.30",
            "PAN_SS": "접수중", "ALL_CNT": str(total),
        }]},
    ])


class PhaseOneTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "data"
        self.api_config = self.root / "apis.ini"
        self.api_config.write_text("", encoding="utf-8")
        self.today = datetime.now(KST).date()

    def command(self, *args, exit_code=0):
        result = subprocess.run(
            [sys.executable, "-m", "pdis", "--data-dir", str(self.data), *args],
            check=False, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, exit_code, (result.stdout, result.stderr))
        return json.loads(result.stdout)

    def import_file(self, path, payload, exit_code=0):
        path.write_bytes(payload)
        return self.command("import", "--source", "hug", "--file", str(path), exit_code=exit_code)

    def test_hug_reimport_and_offline_replay_keep_one_snapshot_and_original_bytes(self):
        file = self.root / "hug.csv"
        payload = csv_bytes([HUG_ROW, HUG_ROW], "cp949")
        first = self.import_file(file, payload)
        again = self.command("import", "--source", "hug", "--file", str(file))
        file.unlink()
        replay = self.command("replay", "--run", str(first["id"]))
        self.assertEqual(first["encoding"], "cp949")
        self.assertEqual(first["snapshot_id"], again["snapshot_id"])
        self.assertEqual(first["snapshot_id"], replay["snapshot_id"])
        self.assertEqual(replay["parent_run_id"], first["id"])
        self.assertEqual((self.data / first["relative_path"]).read_bytes(), payload)
        with closing(open_database(self.data)) as db:
            rows = db.execute(
                """
                SELECT record_number, exclusive_area_sqm, deposit_krw, application_start_time, contract_start_date
                FROM hug_snapshot_row ORDER BY record_number
                """
            ).fetchall()
            self.assertEqual([tuple(row) for row in rows], [
                (2, "33.060", 0, "10:00", None), (3, "33.060", 0, "10:00", None),
            ])
            self.assertEqual(report(db, self.today)["latest_successful_import"]["id"], again["id"])

    def test_partial_and_failed_imports_preserve_last_successful_import(self):
        file = self.root / "hug.csv"
        original = self.import_file(file, csv_bytes([HUG_ROW]))
        partial = self.import_file(file, csv_bytes([HUG_ROW, ("bad row",)]), exit_code=2)
        failed = self.import_file(file, b"<html>blocked</html>", exit_code=1)
        self.assertEqual((partial["accepted_rows"], partial["rejected_rows"]), (1, 1))
        self.assertEqual(failed["error"], "unexpected HUG CSV header")
        daily = self.command("report", "--date", self.today.isoformat())
        self.assertEqual(daily["latest_successful_import"]["id"], original["id"])
        self.assertEqual(daily["import_completion"], {"successful": 1, "attempted": 3})
        empty = self.import_file(file, csv_bytes([]))
        self.assertEqual((empty["status"], empty["accepted_rows"]), ("empty", 0))

    def test_replay_reports_corrupted_raw_bytes(self):
        run = self.import_file(self.root / "hug.csv", csv_bytes([HUG_ROW]))
        (self.data / run["relative_path"]).write_bytes(b"not the original")
        failure = self.command("replay", "--run", str(run["id"]), exit_code=1)
        self.assertEqual(failure["status"], "failed")
        self.assertIn("hash", failure["error"])

    def test_v1_database_migrates_runs_with_foreign_keys(self):
        self.data.mkdir()
        with closing(sqlite3.connect(self.data / "pdis.sqlite3")) as db:
            schema = Path(__file__).resolve().parents[1] / "src/pdis/storage/schema.sql"
            db.executescript(schema.read_text(encoding="utf-8"))
            with db:
                db.execute("INSERT INTO source VALUES ('hug', 'test', 'https://example.test')")
                db.execute(
                    """
                    INSERT INTO collection_run (id, source_code, mode, started_at, status)
                    VALUES (1, 'hug', 'import', '2026-09-01', 'running')
                    """
                )
                db.execute(
                    """
                    INSERT INTO collection_run (id, source_code, mode, parent_run_id, started_at, status)
                    VALUES (2, 'hug', 'replay', 1, '2026-09-01', 'running')
                    """
                )
        with closing(open_database(self.data)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("SELECT parent_run_id FROM collection_run WHERE id=2").fetchone()[0], 1)

    def test_concurrent_database_initialization(self):
        def initialize():
            with closing(open_database(self.data)) as db:
                return db.execute("PRAGMA user_version").fetchone()[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(lambda _: initialize(), range(2))), [SCHEMA_VERSION, SCHEMA_VERSION])

    def run_lh(self, db, responses):
        with patch.dict(os.environ, {"PDIS_LH_SERVICE_KEY": "test-key"}), patch(
            "pdis.api_collection.request_page", side_effect=responses
        ), patch("pdis.api_collection.sleep"):
            return run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)

    def test_successful_api_pages_and_a_to_b_to_a_version_history(self):
        with closing(open_database(self.data)) as db:
            first = self.run_lh(db, [lh_page(1, 2, "A"), lh_page(2, 2, "another", "0000001002")])
            same = self.run_lh(db, [lh_page(1, 1, "A")])
            changed = self.run_lh(db, [lh_page(1, 1, "B")])
            restored = self.run_lh(db, [lh_page(1, 1, "A")])
            self.assertEqual(first["new_count"], 2)
            self.assertEqual(same["unchanged_count"], 1)
            self.assertEqual((changed["changed_count"], restored["changed_count"]), (1, 1))
            self.assertEqual(db.execute("SELECT count(*) FROM notice_version").fetchone()[0], 4)
            self.assertEqual(replay_api(db, self.data, first)["parsed_pages"], 2)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_retry_429_and_terminal_errors_preserve_attempts_and_last_success(self):
        with closing(open_database(self.data)) as db:
            healthy = self.run_lh(db, [HttpResponse(429, b"limit", "1"), lh_page(1, 1, "A")])
            partial = self.run_lh(db, [lh_page(1, 2, "B"), HttpResponse(403, b"blocked")])
            self.assertEqual(healthy["status"], "success")
            self.assertEqual(partial["status"], "partial")
            self.assertEqual(partial["error"], "HTTP 403")
            attempts = db.execute("SELECT http_status FROM api_fetch_attempt ORDER BY run_id, page_number, attempt_number")
            self.assertEqual([row[0] for row in attempts], [429, 200, 200, 403])
            self.assertEqual(report(db, self.today)["latest_successful_api_runs"][0]["id"], healthy["id"])
            self.assertEqual(db.execute("SELECT count(*) FROM notice_version").fetchone()[0], 1)

    def test_repeated_pages_and_gateway_error_do_not_publish(self):
        with closing(open_database(self.data)) as db:
            repeated = self.run_lh(db, [lh_page(1, 2, "A"), lh_page(2, 2, "A")])
            gateway = self.run_lh(db, [
                HttpResponse(200, b"<OpenAPI_ServiceResponse><returnReasonCode>30</returnReasonCode></OpenAPI_ServiceResponse>")
            ])
            self.assertEqual(repeated["status"], "partial")
            self.assertIn("repeated", repeated["error"])
            self.assertEqual((gateway["status"], gateway["error"]), ("failed", "gateway result 30"))
            self.assertEqual(db.execute("SELECT count(*) FROM notice").fetchone()[0], 0)

    def test_lh_date_range_is_sent_and_the_provider_must_echo_it(self):
        with closing(open_database(self.data)) as db, patch.dict(
            os.environ, {"PDIS_LH_SERVICE_KEY": "test-key"}
        ), patch(
            "pdis.api_collection.request_page", return_value=lh_page(1, 1, "out of range", start="20260801")
        ) as request:
            run = run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)
            self.assertEqual(run["status"], "failed")
            self.assertIn("requested announcement date range", run["error"])
            parameters = request.call_args.args[1]
            self.assertEqual(parameters["PAN_ST_DT"], "20260901")
            self.assertEqual(parameters["PAN_ED_DT"], "20260930")
            self.assertEqual(db.execute("SELECT count(*) FROM notice").fetchone()[0], 0)

    def test_storage_failure_rolls_back_versions_and_preserves_raw_attempt(self):
        with closing(open_database(self.data)) as db:
            initial = self.run_lh(db, [lh_page(1, 1, "original")])
            with db:
                db.execute("""
                    CREATE TRIGGER test_fail_version BEFORE INSERT ON notice_version
                    BEGIN SELECT RAISE(ABORT, 'simulated storage error'); END
                """)
            failure = self.run_lh(db, [lh_page(1, 1, "change")])
            self.assertEqual(failure["status"], "partial")
            self.assertEqual(db.execute("SELECT count(*) FROM notice_version").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM api_fetch_attempt").fetchone()[0], 2)
            self.assertEqual(report(db, self.today)["latest_successful_api_runs"][0]["id"], initial["id"])
            with db:
                db.execute("DROP TRIGGER test_fail_version")
            retried = self.run_lh(db, [lh_page(1, 1, "change")])
            self.assertEqual((retried["status"], retried["changed_count"]), ("success", 1))

    def test_page_budget_and_deferred_rate_limit_do_not_retry_or_publish(self):
        with closing(open_database(self.data)) as db:
            with patch.dict(os.environ, {"PDIS_LH_SERVICE_KEY": "test-key"}), patch(
                "pdis.api_collection.request_page", return_value=lh_page(1, 2, "A")
            ) as request:
                query = Query(QUERY.start, QUERY.end, page_size=1, max_pages=1)
                partial = run_api(db, self.data, SOURCES["lh"], query, api_config=self.api_config)
                self.assertEqual(partial["status"], "partial")
                self.assertIn("page budget", partial["error"])
                self.assertEqual(request.call_count, 1)
            with patch.dict(os.environ, {"PDIS_LH_SERVICE_KEY": "test-key"}), patch(
                "pdis.api_collection.request_page", return_value=HttpResponse(429, b"limit", "3600")
            ) as request, patch("pdis.api_collection.sleep") as wait:
                deferred = run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)
                self.assertEqual(deferred["status"], "failed")
                self.assertIn("deferred", deferred["error"])
                self.assertEqual(request.call_count, 1)
                wait.assert_not_called()
            self.assertEqual(db.execute("SELECT count(*) FROM notice_version").fetchone()[0], 0)

    def test_utf8_source_formats_and_zero_response(self):
        myhome = {
            "header": {"resultCode": "00"},
            "body": {"pageNo": 1, "numOfRows": 1, "totalCount": 1, "item": {
                "pblancId": 8, "houseSn": 0, "pblancNm": "테스트", "rcritPblancDe": 20260901,
                "rentGtn": 0, "mtRntchrg": 34500,
            }},
        }
        ih = {
            "header": {"resultCode": "200"},
            "body": {"pageNo": 1, "numOfRows": 1, "totalCount": 1, "posts": [{
                "sj": "테스트", "link": "https://www.ih.co.kr/notice?bcd=notice&msg_seq=10",
                "crtYmd": "2026-09-01",
            }]},
        }
        for source, body in (("myhome", myhome), ("ih", ih)):
            page = parse_page(source, as_response(body).body, 1, 1)
            record = notice_record(source, page.records[0])
            self.assertEqual(record.fields["announced_date"], "2026-09-01")
            self.assertEqual(record.external_id, "8" if source == "myhome" else "notice:10")
        record = notice_record("myhome", myhome["body"]["item"])
        self.assertEqual(record.fields["source_house_serial"], "0")
        self.assertTrue(record.unit_id.startswith("row:"))
        with closing(open_database(self.data)) as db:
            empty = self.run_lh(db, [lh_page(1, 0)])
            self.assertEqual((empty["status"], empty["new_count"]), ("empty", 0))

    def test_myhome_repeated_zero_house_serial_preserves_distinct_supply_rows(self):
        base = {"pblancId": 21640, "pblancNm": "경기 임대주택 모집공고", "houseSn": 0, "rcritPblancDe": 20261204}
        rows = [
            {**base, "signguNm": "", "sumSuplyCo": 20},
            {**base, "signguNm": "시흥시", "sumSuplyCo": 145},
            {**base, "signguNm": "", "sumSuplyCo": 25},
        ]
        query = Query(date(2026, 12, 1), date(2026, 12, 31), page_size=20)

        def page(batch):
            return as_response({
                "header": {"resultCode": "00"},
                "body": {"pageNo": 1, "numOfRows": 20, "totalCount": len(batch), "item": batch},
            })

        with closing(open_database(self.data)) as db, patch.dict(os.environ, {"PDIS_MYHOME_SERVICE_KEY": "test-key"}), patch(
            "pdis.api_collection.request_page", side_effect=[page(rows), page(rows[::-1])]
        ):
            first = run_api(db, self.data, SOURCES["myhome"], query, api_config=self.api_config)
            second = run_api(db, self.data, SOURCES["myhome"], query, api_config=self.api_config)
            self.assertEqual((first["status"], first["new_count"]), ("success", 3))
            self.assertEqual((second["status"], second["unchanged_count"]), ("success", 3))
            self.assertEqual(db.execute("SELECT count(*) FROM notice").fetchone()[0], 1)
            stored = db.execute("SELECT content_json FROM notice_version").fetchall()
            self.assertCountEqual([json.loads(row[0])["supply_count"] for row in stored], [20, 145, 25])

    def test_missing_key_sends_no_request_and_creates_no_run(self):
        with closing(open_database(self.data)) as db, patch.dict(os.environ, {"PDIS_LH_SERVICE_KEY": ""}), patch(
            "pdis.api_collection.request_page"
        ) as request:
            with self.assertRaisesRegex(ValueError, "PDIS_LH_SERVICE_KEY"):
                run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)
            request.assert_not_called()
            self.assertEqual(db.execute("SELECT count(*) FROM collection_run").fetchone()[0], 0)

    def test_collect_reads_local_endpoint_and_encoded_key_without_logging_key(self):
        endpoint = "https://apis.data.go.kr/fixture/test"
        key = "file%2Bkey%3D"
        self.api_config.write_text(f"[lh]\nendpoint = {endpoint}\nservice_key = {key}\n", encoding="utf-8-sig")
        output = io.StringIO()
        with patch.dict(os.environ, {"PDIS_LH_SERVICE_KEY": ""}), patch(
            "pdis.api_config.DEFAULT_API_CONFIG", self.api_config
        ), patch("pdis.api_collection.request_page", return_value=lh_page(1, 0)) as request, patch(
            "sys.stdout", output
        ):
            result = main([
                "--data-dir", str(self.data), "collect", "--source", "lh",
                "--start", "2026-09-01", "--end", "2026-09-30", "--page-size", "1",
            ])
        self.assertEqual(result, 0)
        self.assertEqual(request.call_args.args[0].endpoint, endpoint)
        self.assertEqual(request.call_args.args[2], key)
        self.assertNotIn(key, output.getvalue())
        self.assertNotIn(key.encode(), (self.data / "pdis.sqlite3").read_bytes())

    def test_file_key_takes_precedence_and_unrelated_environment_key_is_not_forwarded(self):
        with closing(open_database(self.data)) as db, patch.dict(
            os.environ, {"PDIS_LH_SERVICE_KEY": "environment-key"}
        ), patch("pdis.api_collection.request_page", return_value=lh_page(1, 0)) as request:
            self.api_config.write_text("[lh]\nservice_key = file-key\n", encoding="utf-8")
            self.assertEqual(
                run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)["status"], "empty"
            )
            self.assertEqual(request.call_args.args[2], "file-key")
            request.reset_mock()
            self.api_config.write_text("[lh]\nendpoint = https://example.test/api\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "service_key"):
                run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)
            request.assert_not_called()

    def test_invalid_config_errors_do_not_echo_keys_or_send_requests(self):
        with closing(open_database(self.data)) as db, patch("pdis.api_collection.request_page") as request:
            self.api_config.write_text("[lh]\nservice_key = private-key\ninvalid private-key\n", encoding="utf-8")
            with self.assertRaises(ValueError) as failure:
                run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)
            self.assertNotIn("private-key", str(failure.exception))
            self.api_config.write_text("[lh]\nendpoint = http://example.test/api\nservice_key = private-key\n",
                                       encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                run_api(db, self.data, SOURCES["lh"], QUERY, api_config=self.api_config)
            request.assert_not_called()
