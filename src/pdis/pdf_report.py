import html
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from pdis.storage.database import KST

CLOSED = {"마감", "공고 전체 마감", "취소"}
SOON_DAYS = 7
QUOTE_LENGTH = 160
UNKNOWN = '<span class="unknown">확인 필요</span>'
COMMENTARY_HINT = ("AI가 이 리포트의 표와 같은 자료로 쓴 해설입니다. 숫자와 인용은 자동으로 대조했지만 문장의 뜻은 사람이 확인하지 않았습니다.")
SOURCE_LABELS = {"lh": "LH", "myhome": "마이홈", "ih": "iH", "applyhome": "청약홈", "hug_api": "HUG 든든전세",
                 "sh_api": "SH 공고홍보", "gh": "GH", "sh_portal": "SH 서울주거포털", "gmuc": "광명도시공사"}
STYLE = """
@page { size: A4; margin: 15mm 14mm 16mm; @bottom-center { content: counter(page) " / " counter(pages);
  font: 8pt "Malgun Gothic", sans-serif; color: #5a6675; } }
body { margin: 0; font: 9.5pt/1.5 "Malgun Gothic", "Noto Sans KR", sans-serif; color: #1c2430;
  word-break: keep-all; overflow-wrap: anywhere; }
h1 { margin: 0; font-size: 20pt; } h2 { margin: 7mm 0 1mm; font-size: 13pt; break-after: avoid; }
p { margin: 0; } .meta, .hint { color: #5a6675; } .hint { font-size: 8.5pt; margin-bottom: 2mm; break-after: avoid; }
.warn { margin-top: 4mm; padding: 2.5mm 4mm; border: 1px solid #d9a441; background: #fdf6e6; }
.totals { display: grid; grid-template-columns: repeat(4, 1fr); margin: 5mm 0 2mm;
  border-top: 2px solid #1c2430; border-bottom: 1px solid #c9d0d8; }
.totals p { padding: 2.5mm 1mm; font-size: 8.5pt; color: #5a6675; }
.totals b { display: block; font-size: 18pt; line-height: 1.3; color: #1c2430; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; } thead { display: table-header-group; }
th { padding: 1.2mm; text-align: left; font-size: 8.5pt; color: #5a6675; border-bottom: 1px solid #1c2430; }
td { padding: 2mm 1.2mm; vertical-align: top; border-bottom: 1px solid #e2e6ea; } tr { break-inside: avoid; }
.place { width: 22mm; } .when { width: 34mm; } .rent { width: 46mm; }
small { display: block; font-size: 8pt; color: #5a6675; } a { color: #1d4f91; text-decoration: none; }
.unknown { color: #a4551e; } .soon { font-weight: bold; color: #a12622; }
.note { margin: 2mm 0 3mm; padding-left: 3mm; border-left: 2px solid #1d4f91; break-inside: avoid; }
.tag { padding: 0 1.2mm; border: 1px solid #1d6b4f; color: #1d6b4f; font-size: 7.5pt; }
"""


def notice_id(notice: dict) -> tuple:
    return notice["source"], notice["external_id"] or notice["official_url"] or notice["title"]


def previous_summary(folder: Path, day: str) -> dict | None:
    paths = sorted(path for path in folder.glob("????-??-??_공고요약.json") if path.name[:10] < day)
    return json.loads(paths[-1].read_text(encoding="utf-8")) if paths else None


def collection_state(database: sqlite3.Connection, day: date) -> tuple[str | None, list[str]]:
    """Time of the last successful query, and the sources whose latest attempt of the day did not finish."""
    start = datetime.combine(day, time.min, tzinfo=KST).astimezone(timezone.utc)
    bounds = [moment.isoformat(timespec="microseconds") for moment in (start, start + timedelta(days=1))]
    last = database.execute(
        "SELECT max(finished_at) FROM collection_run WHERE mode = 'collect' "
        "AND status IN ('success', 'empty') AND finished_at < ?", bounds[1:],
    ).fetchone()[0]
    latest = {}
    for source, query, status in database.execute(
        "SELECT source_code, query_json, status FROM collection_run WHERE mode = 'collect' "
        "AND started_at >= ? AND started_at < ? ORDER BY started_at, id", bounds,
    ):
        latest[source, query] = status
    failed = dict.fromkeys(SOURCE_LABELS.get(source, source) for (source, _), status in latest.items()
                           if status not in ("success", "empty"))
    return last, list(failed)


def amount_range(values: list[int | None], unit: int, suffix: str) -> str:
    known = sorted({value for value in values if value is not None})
    if not known:
        return UNKNOWN
    texts = [f"{value / unit:,.4f}".rstrip("0").rstrip(".") for value in (known[0], known[-1])]
    return "~".join(dict.fromkeys(texts)) + suffix


def rent_cell(notice: dict) -> str:
    terms = notice["rent_terms"]
    if not terms:
        return "계약 시 안내" if notice["rent_state"] == "deferred" else UNKNOWN
    deposit = amount_range([term["deposit_krw"] for term in terms], 10_000, "만원")
    rent = amount_range([term["monthly_rent_krw"] for term in terms], 1, "원")
    pages = sorted({term["evidence"]["pdf_page"] for term in terms if term["evidence"].get("pdf_page")})
    basis = f"공고문 PDF {', '.join(map(str, pages))}쪽" if pages else "API 공급정보"
    return f"보증금 {deposit}<br>월세 {rent}<small>조건 {len(terms)}개 · {basis}</small>"


def moment_text(value: str) -> str:
    day = date.fromisoformat(value[:10])
    return f"{day.month}월 {day.day}일" + (f" {value[11:16]}" if len(value) > 10 else "")


def next_window(application: dict, day: date) -> dict:
    """The whole application period, or the first rank that is still open or coming."""
    stages = application.get("stages") or []
    return next((stage for stage in stages if stage["deadline"][:10] >= day.isoformat()), application)


def when_cell(notice: dict, day: date) -> str:
    application = notice["application"]
    window = next_window(application, day)
    deadline, start = window["deadline"], window["start"]
    if application["schedule_conflict"]:
        return f"{UNKNOWN}<small>자료마다 접수 일정이 다름</small>"
    if not deadline:
        return UNKNOWN + (f"<small>{moment_text(start)} 접수 시작</small>" if start else "")
    left = (date.fromisoformat(deadline[:10]) - day).days
    style = ' class="soon"' if left <= SOON_DAYS else ""
    scope = f"{html.escape(window['scope'])} " if window is not application else ""
    cell = f"<span{style}>{scope}{moment_text(deadline)}</span><small>{'오늘 마감' if left == 0 else f'{left}일 남음'}</small>"
    if start and start[:10] > day.isoformat():
        cell += f"<small>{moment_text(start)} 접수 시작</small>"
    for stage in application.get("stages") or []:
        if stage["deadline"] > deadline:
            cell += f"<small>{html.escape(stage['scope'])} {moment_text(stage['deadline'])}</small>"
    return cell


def notice_details(notice: dict) -> tuple[str, str, str, list[str]]:
    """Who may apply, homes offered, how to apply and its limits, from the reviewed PDF or the official page."""
    if groups := notice.get("supply_types"):
        rules = ([rule["text"] for rule in groups[0]["eligibility"]["requirements"]] if len(groups) == 1
                 else [", ".join(dict.fromkeys(group["audience"] for group in groups))])
        return " ".join(rules), "", "·".join(dict.fromkeys(group["application"]["channel"] for group in groups)), []
    details = notice.get("notice_details") or {}
    return (" ".join(details.get("eligibility", [])), details.get("supply") or "",
            "·".join(details.get("channels", [])), details.get("channel_notes", []))


def quote(text: str) -> str:
    return html.escape(text if len(text) <= QUOTE_LENGTH else text[:QUOTE_LENGTH].rstrip() + "… (이하 공고 확인)")


def notice_row(notice: dict, before: dict | None, day: date) -> str:
    url = notice["official_url"] or ""
    title = html.escape(notice["title"])
    if urlsplit(url).scheme in ("http", "https"):
        title = f'<a href="{html.escape(url)}">{title}</a>'
    facts = [f"게시 {notice['posted_date']}" if notice["posted_date"] else "게시일 미확인",
             SOURCE_LABELS.get(notice["source"], notice["source"])]
    if before is not None:
        old = before.get(notice_id(notice))
        if old is None:
            title = f'<span class="tag">새로 확인</span> {title}'
        else:
            was, current = old["application"]["deadline"], notice["application"]["deadline"]
            if was and current and was[:10] != current[:10]:
                title = f'<span class="tag">변경</span> {title}'
                facts.append(f"마감일 {moment_text(was[:10])} → {moment_text(current[:10])}")
    cities = notice.get("cities", [])
    place = html.escape(notice["section"])
    if cities:
        more = f" 외 {len(cities) - 1}곳" if len(cities) > 1 else ""
        place += f"<small>{html.escape(cities[0])}{more}</small>"
    eligibility, supply, channel, limits = notice_details(notice)
    details = "".join(f"<small><b>{label}</b> {quote(text)}</small>"
                      for label, text in (("신청 자격", eligibility), ("공급", supply)) if text)
    schedule = when_cell(notice, day)
    if channel:
        schedule += f"<small><b>접수 방법</b> {quote(channel)}</small>"
    schedule += "".join(f"<small>{quote(text)}</small>" for text in limits)
    for evidence in notice["application"].get("evidence", []):
        if checked := evidence.get("checked_at"):
            # The detail address is a list position that later opens another notice, so it is not linked.
            checked = datetime.fromisoformat(checked).astimezone(KST).isoformat(timespec="minutes")
            schedule += f"<small>상세 확인 {moment_text(checked)}</small>"
            break
        if evidence.get("kind") == "official_notice" and urlsplit(evidence["official_url"]).scheme == "https":
            schedule += f'<small><a href="{html.escape(evidence["official_url"])}">일정 근거</a></small>'
            break
    if note := notice["application"].get("note"):
        schedule += f"<small>{html.escape(note)}</small>"
    return (f'<tr><td>{place}</td><td>{title}<small>{html.escape(" · ".join(facts))}</small>{details}</td>'
            f"<td>{schedule}</td><td>{rent_cell(notice)}</td></tr>")


def commentary_html(entries: list[dict]) -> str:
    parts = []
    for entry in entries:
        title = html.escape(entry["title"])
        if entry["official_url"]:
            title = f'<a href="{html.escape(entry["official_url"])}">{title}</a>'
        evidence = [item for statement in entry["statements"] for item in statement["evidence"]]
        pages = sorted({item["pdf_page"] for item in evidence if item["pdf_page"]})
        basis = [f"공고문 PDF {', '.join(map(str, pages))}쪽"] if pages else []
        basis += [label for kind, label in (("official_page", "공식 상세"), ("api", "API 공급정보"))
                  if any(item["kind"] == kind for item in evidence)]
        text = " ".join(html.escape(statement["text"].strip()) for statement in entry["statements"])
        parts.append(f'<div class="note"><b>{title}</b><br>{text}<small>근거 {" · ".join(basis) or "미확인 항목"}</small></div>')
    return "".join(parts)


def report_html(payload: dict, before: dict | None, collected: str | None, problems: list[str], now: datetime,
                commentary: list[dict] = (), commentary_problem: str | None = None) -> str:
    day = date.fromisoformat(payload["date"])
    limit = (day + timedelta(days=SOON_DAYS)).isoformat()
    known = {notice_id(notice): notice for notice in before["notices"]} if before else None
    active = [notice for notice in payload["notices"] if notice["application_status"] not in CLOSED]
    soon, later, unclear = [], [], []
    for notice in active:
        deadline = next_window(notice["application"], day)["deadline"]
        if notice["application"]["schedule_conflict"] or not deadline:
            unclear.append(notice)
        else:
            (soon if deadline[:10] <= limit else later).append(notice)
    for group in (soon, later):
        group.sort(key=lambda notice: (next_window(notice["application"], day)["deadline"], notice["title"]))
    unclear.sort(key=lambda notice: (notice["posted_date"] or "", notice["title"]), reverse=True)
    fresh = "-" if known is None else sum(notice_id(notice) not in known for notice in active)

    at = datetime.fromisoformat(collected).astimezone(KST) if collected else None
    warnings = []
    if at is None:
        warnings.append("성공한 수집 기록이 없습니다.")
    elif at.date() != day:
        warnings.append(f"오늘 수집한 자료가 없습니다. {at.month}월 {at.day}일까지 저장한 자료로 만들었습니다.")
    if problems:
        warnings.append(f"수집하지 못했거나 일부만 확인한 곳: {', '.join(problems)}. 빠진 공고가 있을 수 있습니다.")
    if commentary_problem:
        warnings.append(f"{commentary_problem}. 해설 없이 수집한 자료만 표시합니다.")
    totals = ((len(active), "마감되지 않은 공고"), (fresh, "새로 확인한 공고"),
              (len(soon), f"{SOON_DAYS}일 안에 마감"), (len(unclear), "일정 확인 필요"))
    parts = [f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>공공임대 데일리 리포트 {day}</title>'
             f"<style>{STYLE}</style></head><body><h1>공공임대 데일리 리포트</h1>",
             f'<p class="meta">{day.year}년 {day.month}월 {day.day}일 {"월화수목금토일"[day.weekday()]}요일 · '
             f'마지막 수집 {f"{at:%m-%d %H:%M}" if at else "없음"} · 작성 {now:%H:%M}</p>']
    parts.extend(f'<p class="warn">{html.escape(text)}</p>' for text in warnings)
    parts.append('<div class="totals">' + "".join(f"<p><b>{value}</b>{label}</p>" for value, label in totals) + "</div>")
    if before:
        parts.append(f'<p class="hint">새로 확인한 공고와 변경은 {moment_text(before["date"])} 요약과 비교한 결과입니다.</p>')
    chosen, others = ([entry for entry in commentary if (entry["section"] == "priority") is first] for first in (True, False))
    if chosen:
        parts.append(f'<h2>먼저 볼 공고 ({len(chosen)}건)</h2><p class="hint">{COMMENTARY_HINT}</p>{commentary_html(chosen)}')
    for title, hint, group in (
        (f"{SOON_DAYS}일 안에 마감", "마감 시각이 없으면 공식 공고에서 확인하세요.", soon),
        ("접수 중이거나 예정", "마감이 빠른 순서입니다.", later),
        ("일정 확인이 필요한 공고", "수집한 자료에서 마감일을 확정하지 못했습니다. 이미 마감됐을 수 있습니다. "
         "최근 게시 순서입니다.", unclear),
    ):
        parts.append(f"<h2>{title} ({len(group)}건)</h2>")
        if not group:
            parts.append('<p class="hint">해당하는 공고가 없습니다.</p>')
            continue
        parts.append(f'<p class="hint">{hint}</p><table><thead><tr><th class="place">지역</th><th>공고</th>'
                     '<th class="when">마감</th><th class="rent">보증금 · 월세</th></tr></thead><tbody>')
        parts.extend(notice_row(notice, known, day) for notice in group)
        parts.append("</tbody></table>")
    if others:
        parts.append(f'<h2>공고별 해설 ({len(others)}건)</h2><p class="hint">{COMMENTARY_HINT}</p>{commentary_html(others)}')
    parts.append('<p class="hint" style="margin-top: 6mm">금액은 공고에 나온 조건의 최저~최고이며 신청 유형에 따라 다릅니다. '
                 "신청 자격이 보이지 않는 공고는 수집한 자료에서 확인하지 못한 것입니다. 자격과 최종 조건은 공식 공고에서 확인하세요.</p></body></html>")
    return "".join(parts)


def find_browser() -> str | None:
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        for name in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if os.environ.get(root) and (path := Path(os.environ[root], name)).is_file():
                return str(path)
    return next(filter(None, map(shutil.which, ("microsoft-edge", "google-chrome", "chromium"))), None)


def print_pdf(content: str, output: Path) -> None:
    browser = find_browser()
    if browser is None:
        raise ValueError("PDF를 만들 Edge 또는 Chrome을 찾지 못했습니다")
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        page, printed = Path(folder, "report.html"), Path(folder, "report.pdf")
        page.write_text(content, encoding="utf-8")
        try:
            subprocess.run(
                [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
                 f"--user-data-dir={Path(folder, 'profile')}", f"--print-to-pdf={printed}", page.as_uri()],
                stdin=subprocess.DEVNULL, capture_output=True, timeout=90,
            )
        except subprocess.TimeoutExpired:
            raise ValueError("PDF 변환 시간이 초과되었습니다") from None
        raw = printed.read_bytes() if printed.is_file() else b""
    if not raw.startswith(b"%PDF-"):
        raise ValueError("브라우저가 PDF를 만들지 못했습니다")
    temporary = output.with_suffix(".pdf.tmp")
    try:
        temporary.write_bytes(raw)
        temporary.replace(output)
    except PermissionError:
        raise ValueError(f"PDF를 저장하지 못했습니다. 열려 있는 {output.name}을 닫고 다시 실행하세요") from None
    finally:
        temporary.unlink(missing_ok=True)


def write_pdf_report(database: sqlite3.Connection, summary: Path, now: datetime, problems: list[str],
                     commentary: list[dict] = (), commentary_problem: str | None = None) -> Path:
    payload = json.loads(summary.read_text(encoding="utf-8"))
    collected, failed = collection_state(database, now.date())
    output = summary.with_name(f"{payload['date']}_데일리리포트.pdf")
    print_pdf(report_html(payload, previous_summary(summary.parent, payload["date"]), collected,
                          [*failed, *problems], now, commentary, commentary_problem), output)
    return output
