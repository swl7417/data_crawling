import importlib.util
import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "watch_worklog", Path(__file__).resolve().parents[1] / "tools" / "watch_worklog.py")
watch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(watch)


def log(*entries, status="완료"):
    return "## 기록\n\n" + "\n".join(
        f"### 2026-12-29 01:{59 - number} KST · {author} · 작업\n- 상태: {status if number == 0 else '완료'}\n- 변경 파일: {files}\n"
        for number, (author, files) in enumerate(entries))


class WatchWorklogTests(unittest.TestCase):
    def count(self, author, *entries):
        return len(watch.pending_entries(log(*entries), author))

    def test_only_code_changes_after_the_reviewers_last_entry_need_review(self):
        code, review = "`src/pdis/batch.py`, `docs/WORKLOG.md`", "`docs/WORKLOG.md`, `README.md`"
        self.assertEqual(self.count("Codex", ("Codex", code), ("Codex", code), ("Claude", code)), 2)
        self.assertEqual(self.count("Codex", ("Codex", review), ("Codex", code), ("Claude", code)), 1)
        self.assertEqual(self.count("Codex", ("Codex", review), ("Claude", code)), 0)
        self.assertEqual(self.count("Codex", ("Claude", review), ("Codex", code)), 0)
        self.assertEqual(self.count("Claude", ("Claude", "`pyproject.toml`"), ("Codex", code)), 1)
        self.assertEqual(watch.pending_entries("", "Codex"), [])

    def test_unfinished_latest_entry_holds_the_review(self):
        code = ("Codex", "`src/pdis/batch.py`")
        for status in ("승인 대기", "중단"):
            self.assertEqual(watch.pending_entries(log(code, code, status=status), "Codex"), [])
        self.assertEqual(len(watch.pending_entries(log(code, code, status="완료 (미커밋)"), "Codex")), 2)

    def test_automatic_mode_hands_over_the_turn_after_a_review(self):
        review = "`docs/WORKLOG.md`"
        text = log(("Codex", review), ("Claude", "`src/pdis/batch.py`"))
        auto = text.replace("- 상태: 완료", "- 상태: 완료\n- 모드: 자동", 1)
        self.assertEqual(watch.pending_entries(text, "Codex"), [])
        self.assertEqual(len(watch.pending_entries(auto, "Codex")), 1)
        self.assertEqual(watch.pending_entries(auto, "Claude"), [])
        for status in ("진행 중", "승인 대기", "중단"):
            self.assertEqual(watch.pending_entries(auto.replace("상태: 완료", f"상태: {status}", 1), "Codex"), [])
        # Only the latest entry decides the mode, so an entry without the line ends it.
        ended = auto.replace("## 기록\n\n", "## 기록\n\n### 2026-12-29 02:00 KST · Codex · 종료\n"
                             "- 상태: 완료\n- 변경 파일: `docs/WORKLOG.md`\n\n")
        self.assertEqual(watch.pending_entries(ended, "Codex"), [])

    def test_opinion_request_and_its_answer_wake_without_code_changes(self):
        review = "`docs/WORKLOG.md`"
        asked = log(("Claude", review), ("Codex", review)).replace("- 상태: 완료", "- 상태: 완료\n- 의견 요청: 안건", 1)
        self.assertEqual(len(watch.pending_entries(asked, "Claude")), 1)
        self.assertEqual(watch.pending_entries(asked, "Codex"), [])
        answer = ("### 2026-12-29 02:00 KST · Codex · 의견\n- 상태: 완료\n"
                  "- 의견 답변: 안건\n- 변경 파일: `docs/WORKLOG.md`\n\n")
        answered = asked.replace("## 기록\n\n", "## 기록\n\n" + answer)
        self.assertEqual(len(watch.pending_entries(answered, "Codex")), 1)
        self.assertEqual(watch.pending_entries(answered, "Claude"), [])
        self.assertEqual(watch.pending_entries(answered.replace("- 의견 답변: 안건\n", ""), "Codex"), [])
        self.assertEqual(watch.pending_entries(answered.replace("- 의견 답변: 안건", "- 의견 답변: 다른 안건"),
                                              "Codex"), [])
        self.assertEqual(watch.pending_entries(answered.replace("상태: 완료", "상태: 중단", 1), "Codex"), [])
        # Reading the answer ends the exchange, and an empty line is not a request.
        closed = answered.replace("## 기록\n\n", "## 기록\n\n" + answer.replace("Codex", "Claude").replace("02:00", "02:01"))
        self.assertEqual(watch.pending_entries(closed, "Claude") + watch.pending_entries(closed, "Codex"), [])
        self.assertEqual(watch.pending_entries(asked.replace("의견 요청: 안건", "의견 요청:"), "Claude"), [])

    def test_time_limit_waits_for_a_fresh_entry_to_settle(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "WORKLOG.md"

            def run(text, partner=True):
                path.write_text(text, encoding="utf-8")
                waits = []
                # Every sleep moves the clock 5 seconds past the moment the file was saved.
                now = lambda: path.stat().st_mtime + 5 * len(waits)
                with (patch.object(watch, "WORKLOG", path), patch.object(watch.time, "time", now),
                      patch.object(watch.time, "sleep", waits.append),
                      patch.object(watch, "app_running", return_value=partner),
                      patch.object(watch.sys, "argv", ["watch", "Codex", "--minutes", "0"]),
                      redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding="utf-8"))):
                    return watch.main(), len(waits)

            self.assertEqual(run(log(("Codex", "`src/pdis/batch.py`"))), (0, 12))
            self.assertEqual(run(log(("Claude", "`src/pdis/batch.py`"))), (2, 0))
            # A closed partner app means solo work, but what it left behind is still reviewed.
            self.assertEqual(run(log(("Claude", "`src/pdis/batch.py`")), partner=False), (3, 0))
            self.assertEqual(run(log(("Codex", "`src/pdis/batch.py`")), partner=False), (0, 12))

    def test_partner_app_is_matched_by_exact_process_name(self):
        def running(author, *names):
            output = "".join(f'"{name}","1","Console","1","10 K"\r\n' for name in names).encode()
            with patch.object(watch.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, output)):
                return watch.app_running(author)

        self.assertTrue(running("Codex", "System", "codex.exe"))
        self.assertTrue(running("Claude", "System", "Claude.exe"))
        self.assertFalse(running("Codex", "System", "codex-windows-sandbox-service.exe", "claude.exe"))
        self.assertTrue(running("Codex"))
        for error in (OSError(), subprocess.TimeoutExpired("tasklist", 30), subprocess.CalledProcessError(1, "tasklist")):
            with patch.object(watch.subprocess, "run", side_effect=error):
                self.assertTrue(watch.app_running("Codex"))
