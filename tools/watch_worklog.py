"""Wait until the other worker logs a code change that has not been followed by our own entry.

python tools/watch_worklog.py Claude --minutes 25   # run by Codex
python tools/watch_worklog.py Codex                 # run by Claude

An entry waiting for approval or stopped midway is held until its author logs a finished one.
In automatic mode ("- 모드: 자동") every finished entry hands the turn over, even a review that changed no code.
A "- 의견 요청:" line wakes the other worker without a code change, and the answer wakes the one who asked.
Exit code 0: an entry needs review. Exit code 2: the time limit passed with nothing to review.
Exit code 3: with --minutes only, the other worker's app is closed and nothing is left to review. Work alone:
verify and log your own work without waiting, and stop repeating the watch.
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

WORKLOG = Path(__file__).resolve().parents[1] / "docs" / "WORKLOG.md"
HEADING = re.compile(r"^### 20.* KST · (Claude|Codex) · .*$", re.MULTILINE)


def app_running(author: str) -> bool:
    """Whether the worker's app is open, even in the tray. Assume it is when Windows does not tell us."""
    try:
        result = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, stdin=subprocess.DEVNULL,
                                timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        return True
    names = {line.split(b'","')[0].strip(b'"').lower() for line in result.stdout.splitlines()}
    return len(names) < 2 or f"{author}.exe".lower().encode() in names


def changes_code(entry: str) -> bool:
    """Review-only entries list documents alone; reacting to them would make both workers loop."""
    line = re.search(r"^- 변경 파일:(.*)$", entry, re.MULTILINE)
    if line is None:
        return True
    return any("/" in path and not path.startswith("docs/") or "/" not in path and not path.endswith(".md")
               for path in re.findall(r"`([^`]+)`", line[1]))


def finished(entry: str) -> bool:
    status = re.search(r"^- 상태:(.*)$", entry, re.MULTILINE)
    return status is None or status[1].strip().startswith("완료")


def automatic(entry: str) -> bool:
    return re.search(r"^- 모드:\s*자동\s*$", entry, re.MULTILINE) is not None


def opinion_topic(entry: str, label: str) -> str:
    match = re.search(rf"^- {label}:[ \t]*(.*)$", entry, re.MULTILINE)
    return match[1].strip() if match else ""


def pending_entries(text: str, author: str) -> list[str]:
    """Newest first: the author's code changes logged after the other worker's latest entry.

    Nothing is ready while the author's latest entry is unfinished.
    """
    headings = list(HEADING.finditer(text))
    found = []
    answers = {}
    for heading, following in zip(headings, [*headings[1:], None]):
        entry = text[heading.start():following.start() if following else len(text)]
        if heading[1] != author:
            answer = answers.get(opinion_topic(entry, "의견 요청"))
            if answer and answer not in found:
                found.append(answer)
            break
        latest = heading is headings[0]
        if latest and not finished(entry):
            break
        answer = opinion_topic(entry, "의견 답변")
        if answer and finished(entry):
            answers.setdefault(answer, heading[0])
        if changes_code(entry) or opinion_topic(entry, "의견 요청") or latest and automatic(entry):
            found.append(heading[0])
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("author", choices=("Claude", "Codex"), help="작업을 검증할 상대")
    parser.add_argument("--minutes", type=float, help="최대 대기 시간(분). 생략하면 계속 기다립니다. "
                        "방금 올라온 기록이 있으면 안정될 때까지 더 기다립니다")
    parser.add_argument("--settle", type=float, default=60, help="기록이 바뀌지 않아야 하는 시간(초)")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    deadline = time.monotonic() + args.minutes * 60 if args.minutes is not None else None
    while True:
        try:
            quiet = time.time() - WORKLOG.stat().st_mtime >= args.settle
            entries = pending_entries(WORKLOG.read_text(encoding="utf-8"), args.author)
        except (OSError, UnicodeDecodeError):
            quiet, entries = True, []
        if entries and quiet:
            print(f"검증할 {args.author} 작업", *entries, sep="\n", flush=True)
            return 0
        # A fresh entry may still be being written: outlast the time limit until it settles instead of missing it.
        if deadline is not None and not entries and not app_running(args.author):
            print(f"{args.author} 앱이 꺼져 있어 혼자 운영합니다. 자기 작업은 스스로 검증하고 기록하세요", flush=True)
            return 3
        if deadline is not None and time.monotonic() >= deadline and not entries:
            print(f"새 {args.author} 작업 없음", flush=True)
            return 2
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
