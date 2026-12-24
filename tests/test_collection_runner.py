import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

from pdis.batch import collect
from pdis.collection_settings import load_settings
from pdis.http_api import HttpResponse
from pdis.storage.database import open_database

ROOT = Path(__file__).resolve().parents[1]


class CollectionRunnerTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.config = self.root / "collection.ini"
        self.today = date(2026, 12, 8)

    def test_script_preview_works_from_any_working_directory_without_pythonpath(self):
        self.config.write_text(
            "[collection]\nsources=lh,myhome,ih\nregions=수도권,경기도\n[lh]\ntypes=06,13\n"
            "[period]\nmode=rolling\nlookback_days=14\n"
            "[report]\npriority_cities=부천시,광명시\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, str(ROOT / "run_collection.py"), "--dry-run", "--config", str(self.config)],
            cwd=self.root, env={key: value for key, value in os.environ.items()
                                if key not in ("PYTHONPATH", "PYTHONIOENCODING")},
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("총 10개 조회", result.stdout)
        self.assertIn("검색 지역  서울, 경기, 인천", result.stdout)
        self.assertIn("최근 14일", result.stdout)
        self.assertIn("1. 부천시 → 2. 광명시", result.stdout)
        self.assertIn("마이홈 / 서울", result.stdout)
        self.assertIn("iH / 인천", result.stdout)

    def test_fixed_dates_regions_types_and_paths_from_config(self):
        self.config.write_text(
            "[collection]\nsources=lh,ih,myhome\nregions=41\n"
            "start_date=2026-12-02\nend_date=2026-12-08\npage_size=7\nmax_pages=2\n"
            "data_dir=dataset\napi_config=secrets.ini\n[lh]\ntypes=06,13\n"
            "[report]\npriority_cities=광명시,부천시\n",
            encoding="utf-8",
        )
        settings = load_settings(self.config, self.root, self.today)
        self.assertEqual([(code, q.region, q.housing_type) for code, q in settings.jobs], [
            ("lh", "41", "06"), ("lh", "41", "13"), ("myhome", "41", None),
        ])
        self.assertTrue(all((q.start, q.end, q.page_size, q.max_pages) == (
            date(2026, 12, 2), self.today, 7, 2
        ) for _, q in settings.jobs))
        self.assertEqual(settings.data_dir, self.root / "dataset")
        self.assertEqual(settings.api_config, self.root / "secrets.ini")
        self.assertEqual(settings.priority_cities, ("광명시", "부천시"))

    def test_period_modes_and_region_aliases_use_configured_bounds(self):
        self.config.write_text(
            "[collection]\nsources=lh,myhome,ih\nregions=경기도,41\n"
            "[period]\nmode=rolling\nlookback_days=7\nstart_date=2026-01-01\nend_date=2026-01-07\n"
            "[report]\npriority_cities=광명시,부천시\n[limits]\npage_size=7\nmax_pages=2\n"
            "[paths]\ndata_dir=dataset\napi_config=secrets.ini\n",
            encoding="utf-8",
        )
        settings = load_settings(self.config, self.root, self.today)
        self.assertEqual((settings.start, settings.end, settings.date_mode), (date(2026, 12, 2), self.today, "rolling"))
        self.assertEqual(settings.regions, ("41",))
        self.assertEqual([code for code, _ in settings.jobs], ["lh", "lh", "myhome"])
        self.assertTrue(all((query.page_size, query.max_pages) == (7, 2) for _, query in settings.jobs))
        self.assertEqual(settings.data_dir, self.root / "dataset")
        self.assertEqual(settings.api_config, self.root / "secrets.ini")
        self.assertEqual(settings.priority_cities, ("광명시", "부천시"))

        self.config.write_text(self.config.read_text(encoding="utf-8").replace("rolling", "fixed"), encoding="utf-8")
        fixed = load_settings(self.config, self.root, self.today)
        self.assertEqual((fixed.start, fixed.end, fixed.date_mode), (date(2026, 1, 1), date(2026, 1, 7), "fixed"))

    def test_missing_fixed_dates_and_city_in_province_setting_are_reported(self):
        self.config.write_text("[collection]\nregions=경기\n[period]\nmode=fixed\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "start_date와 end_date"):
            load_settings(self.config, self.root, self.today)
        self.config.write_text("[collection]\nregions=부천시\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "시·도"):
            load_settings(self.config, self.root, self.today)

    def test_batch_continues_after_missing_key_and_reports_shared_notice_once(self):
        self.config.write_text(
            "[collection]\nsources=ih,lh,myhome\nregions=28,41\nlookback_days=7\npage_size=10\n"
            "api_config=keys.ini\n[lh]\ntypes=06\n",
            encoding="utf-8",
        )
        (self.root / "keys.ini").write_text(
            "[ih]\nservice_key=\n[lh]\nservice_key=test-lh\n[myhome]\nservice_key=test-myhome\n",
            encoding="utf-8",
        )
        settings = load_settings(self.config, self.root, self.today)
        url = "https://apply.lh.or.kr/a?panId=100&ccrCnntSysDsCd=03"

        def response(source, parameters, key):
            if source.code == "lh":
                items = []
                if parameters["CNP_CD"] == "41":
                    items.append({
                        "PAN_ID": "100", "CCR_CNNT_SYS_DS_CD": "03", "ALL_CNT": "1", "PAN_NM": "부천시 공고",
                        "DTL_URL": url, "PAN_NT_ST_DT": "2026.12.07", "CLSG_DT": "2026.12.23",
                    })
                payload = [
                    {"dsSch": [parameters]},
                    {"resHeader": [{"SS_CODE": "Y"}], "dsList": items},
                ]
            else:
                payload = {"header": {"resultCode": "03"}}
                if parameters["brtcCode"] == "41":
                    payload = {
                        "header": {"resultCode": "00"},
                        "body": {"pageNo": 1, "numOfRows": 10, "totalCount": 1, "item": [
                            {"pblancId": 1, "houseSn": 1, "pblancNm": "부천시 공고", "rcritPblancDe": 20261207,
                             "url": url, "signguNm": "부천시 오정구"},
                        ]},
                    }
            return HttpResponse(200, json.dumps(payload).encode("utf-8"))

        stream = io.StringIO()
        with patch.dict(os.environ, {"PDIS_IH_SERVICE_KEY": ""}), patch(
            "pdis.api_collection.request_page", side_effect=response
        ), redirect_stdout(stream):
            result = collect(settings, self.today)
        self.assertEqual(result, 2)
        self.assertIn("iH / 인천", stream.getvalue())
        self.assertIn("실패", stream.getvalue())
        self.assertIn("정상 4건", stream.getvalue())
        self.assertEqual(stream.getvalue().count("부천시 | 부천시 공고"), 1)
        self.assertIn("LH, 마이홈 | 주소·시군구", stream.getvalue())
        with closing(open_database(settings.data_dir)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM collection_run").fetchone()[0], 4)
