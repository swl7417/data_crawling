import io
import json
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.api_collection import replay_api
from pdis.batch import main
from pdis.housing.sources.hug import HEADERS
from pdis.http_api import HttpResponse
from pdis.storage.database import get_run, open_database


def response(parameters, rows):
    page = parameters["page"]
    size = parameters["perPage"]
    data = rows[(page - 1) * size:page * size]
    payload = {"page": page, "perPage": size, "totalCount": len(rows), "matchCount": len(rows),
               "currentCount": len(data), "data": data}
    return HttpResponse(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def applyhome_notice(identity, region, address, posted="2026-12-10"):
    return {
        "HOUSE_MANAGE_NO": identity, "PBLANC_NO": identity, "HOUSE_NM": f"{region} 임대주택",
        "SUBSCRPT_AREA_CODE_NM": region, "HSSPLY_ADRES": address, "PBLANC_URL": "https://www.applyhome.co.kr/test",
        "HOUSE_DETAIL_SECD_NM": "공공지원민간임대", "SEARCH_HOUSE_SECD": "0303",
        "RCRIT_PBLANC_DE": posted, "SUBSCRPT_RCEPT_BGNDE": "20261219", "SUBSCRPT_RCEPT_ENDDE": "20261221",
        "TOT_SUPLY_HSHLDCO": 20,
    }


class OdcloudCollectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        config = self.root / "config"
        config.mkdir()
        credentials = config / "keys.ini"
        credentials.write_text(
            "".join(f"[{source}]\nservice_key = fixture-key\n" for source in ("applyhome", "hug_api", "sh_api")),
            encoding="utf-8",
        )
        (config / "collection.ini").write_text(
            "[collection]\nsources=applyhome,hug_api,sh_api\nregions=수도권\n"
            "[period]\nmode=fixed\nstart_date=2026-12-01\nend_date=2026-12-16\n"
            "[limits]\npage_size=2\nmax_pages=5\n[paths]\napi_config=config/keys.ini\n",
            encoding="utf-8",
        )

    def test_batch_filters_capital_area_and_preserves_every_hug_snapshot_row(self):
        hug = dict.fromkeys(HEADERS, None)
        hug.update({"모집공고일자": "2026-09-30", "지역구분명": "서울특별시",
                    "전용면적(제곱미터)": "32.80", "임대보증금액(원)": 150000000})
        fixtures = {
            "applyhome": [
                applyhome_notice("1", "서울", "서울특별시 구로구"),
                applyhome_notice("2", "경기", "경기도 부천시"),
                applyhome_notice("3", "인천", "인천광역시 부평구"),
                applyhome_notice("4", "부산", "부산광역시 부산진구"),
                applyhome_notice("5", "경기", "경기도 광명시", posted="2026-11-01"),
            ],
            "hug_api": [hug, hug],
            "sh_api": [
                {"공고일": 20261210, "부서명": "공급부", "제목": "행복주택 입주자 모집공고", "내용": "공급 안내"},
                {"공고일": 20261210, "부서명": "인사부", "제목": "공사 직원 채용", "내용": None},
            ],
        }
        output = io.StringIO()
        with patch("pdis.api_collection.request_page", side_effect=lambda source, params, _: response(
            params, fixtures[source.code],
        )) as fetch, redirect_stdout(output):
            self.assertEqual(main(self.root, ["--dry-run"]), 0)
            self.assertEqual(fetch.call_count, 0)
            self.assertEqual(main(self.root, []), 0, output.getvalue())
            self.assertEqual(main(self.root, []), 0, output.getvalue())
        self.assertIn("부천시 | 경기 임대주택", output.getvalue())
        data = self.root / "data"
        with closing(open_database(data)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM notice WHERE source_code='applyhome'").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT count(*) FROM notice WHERE source_code='sh_api'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM notice_version").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT count(*) FROM hug_snapshot").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM hug_snapshot_row").fetchone()[0], 2)
            for source, records in (("hug_api", 2), ("applyhome", 5), ("sh_api", 2)):
                run_id = db.execute("SELECT max(id) FROM collection_run WHERE source_code=?", (source,)).fetchone()[0]
                self.assertEqual(replay_api(db, data, get_run(db, run_id))["normalized_records"], records)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_incomplete_snapshot_is_not_published_and_valid_zero_counts_as_empty(self):
        empty = response({"page": 1, "perPage": 2}, [])
        first = HttpResponse(200, json.dumps({
            "page": 1, "perPage": 100, "totalCount": 101, "matchCount": 101,
            "currentCount": 100, "data": [dict.fromkeys(HEADERS)] * 100,
        }, ensure_ascii=False).encode("utf-8"))
        replies = [empty, first, HttpResponse(401, b'{"message":"unauthorized"}'), empty]
        with patch("pdis.api_collection.request_page", side_effect=replies), redirect_stdout(io.StringIO()):
            self.assertEqual(main(self.root, []), 2)
        with closing(open_database(self.root / "data")) as db:
            self.assertEqual([tuple(row) for row in db.execute(
                "SELECT source_code, status FROM collection_run ORDER BY id",
            )], [("applyhome", "empty"), ("hug_api", "partial"), ("sh_api", "empty")])
            self.assertEqual(db.execute("SELECT count(*) FROM hug_snapshot").fetchone()[0], 0)
