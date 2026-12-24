import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pdis.batch import main


class SummaryQueryTests(unittest.TestCase):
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

                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main(root, [*filters, "--from", "2026-12-12"]), 0)
                self.assertEqual(json.loads(output.getvalue())["matches"], [])

                with redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(main(root, [*filters, "--from", "2026-12-12", "--to", "2026-12-11"]), 1)
                self.assertIn("시작일은 종료일 이하", errors.getvalue())
                database.assert_not_called()
                network.assert_not_called()
