import html
import json
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote, urlsplit

from pdis.attachment_archive import archived_context
from pdis.collection_settings import REGION_CODES, REGION_NAMES, CollectionSettings
from pdis.housing.notice_identity import notice_key
from pdis.housing.pdf_notice import PARSER_VERSION, parse_pdf
from pdis.housing.sources.public_api import NoticeRecord
from pdis.ocr_approval import apply_approval, read_approval
from pdis.public_notices import recruitment
from pdis.sh_schedule import load_schedules
from pdis.storage.database import report
from pdis.storage.raw import read_raw

CORRECTION = re.compile(r"^\[(?:정정|정정\s*공고)\]\s*")


@dataclass
class SummaryNotice:
    source: str
    rows: list[dict] = field(default_factory=list)
    pdfs: list[tuple[Path, dict]] = field(default_factory=list)
    pdf_error: bool = False
    archive_regions: set[str] = field(default_factory=set)
    archive_cities: set[str] = field(default_factory=set)
    external_id: str | None = None

    @property
    def title(self) -> str:
        return self.rows[0]["title"]

    @property
    def posted(self) -> str:
        return self.rows[0].get("announced_date") or ""

    @property
    def url(self) -> str:
        row = self.rows[0]
        if self.source == "applyhome":
            return row.get("url") or ""
        return row.get("publisher_url") or row.get("url") or ""


def city_match(city: str, row: dict) -> bool:
    if any(city in (row.get(key) or "") for key in ("city", "district", "address")):
        return True
    name = city[:-1] if city.endswith(("시", "군", "구")) else city
    return re.search(rf"(?<![가-힣]){re.escape(name)}", row["title"]) is not None


def locality_match(city: str, locality: dict) -> bool:
    return locality["city"] in (city, city.removesuffix("시").removesuffix("군"))


def row_regions(row: dict) -> set[str]:
    names = (row.get("region"), (row.get("address") or "").split(" ", 1)[0])
    return {REGION_CODES[name] for name in names if name in REGION_CODES}


def notice_cities(notice: SummaryNotice) -> set[str]:
    """시·군·구 stated by the source, the archive folder or a PDF supply table."""
    names = notice.archive_cities | {item["city"] for _, result in notice.pdfs
                                     for item in result.get("supply_localities", [])}
    for row in notice.rows:
        names.update((row.get(key) or "").split(" ", 1)[0] for key in ("city", "district"))
        names.update((row.get("address") or "").split()[1:2])
    return {name for name in names if name and name not in REGION_CODES and name not in ("시군구", "시군구 미확인", "복수 시군구")}


def titled_cities(notice: SummaryNotice, known: dict[str, set[str]]) -> set[str]:
    """Cities that only the title names, limited to those other notices of the same 시·도 state."""
    return {city for code in notice_regions(notice) for city in known.get(code, ())
            if len(city) > 2 and city.endswith(("시", "군"))
            and re.search(rf"(?<![가-힣]){re.escape(city[:-1])}", notice.title)}


def notice_regions(notice: SummaryNotice) -> set[str]:
    codes = notice.archive_regions.copy()
    for row in notice.rows:
        codes.update(row_regions(row))
    if notice.source == "ih" and not codes:
        codes.add("28")
    return codes


def is_housing_notice(notice: SummaryNotice) -> bool:
    if notice.source == "ih":
        title = re.sub(r"\s+", "", notice.title)
        if re.search(r"상가|접수사이트(?:이용)?안내|당첨자발표", title):
            return False
        # iH files its jeonse tenant recruitment under 주택분양.
        if notice.rows[0].get("category") == "주택분양":
            return "임차인모집공고" in title
        return notice.rows[0].get("category") in {"일반임대", "임대", "매입임대", "전세임대", "임대주택"} and recruitment(
            NoticeRecord("", "", notice.rows[0]),
        )
    return notice.rows[0].get("category") not in {"가정어린이집", "임대상가", "상가", "상가분양", "토지분양"}


def load_notices(database: sqlite3.Connection, settings: CollectionSettings) -> list[SummaryNotice]:
    groups, linked = {}, {}
    for row in database.execute("""
        SELECT n.id, n.source_code, n.external_id, v.content_json
        FROM notice n JOIN notice_version v ON n.id = v.notice_id
        WHERE v.version_number = (SELECT max(latest.version_number) FROM notice_version latest
            WHERE latest.notice_id = n.id AND latest.unit_id = v.unit_id)
        ORDER BY n.source_code = 'myhome', n.id, v.unit_id
    """):
        fields = json.loads(row["content_json"])
        key = notice_key(row["source_code"], row["external_id"], fields)
        group = groups.setdefault(key, SummaryNotice(key[0], external_id=key[1]))
        group.rows.append(fields)
        linked[row["id"]] = group

    by_url = {group.url: group for group in groups.values() if group.url}
    standalone = []
    for row in database.execute("""
        SELECT a.*, n.source_code, n.external_id, r.relative_path, p.parser_version, p.result_json
        FROM notice_attachment a JOIN raw_artifact r ON r.sha256 = a.raw_sha256
        LEFT JOIN notice n ON a.notice_id = n.id
        LEFT JOIN pdf_extraction p ON p.raw_sha256 = a.raw_sha256 AND p.parser_version = (
            SELECT max(latest.parser_version) FROM pdf_extraction latest WHERE latest.raw_sha256 = a.raw_sha256)
        ORDER BY a.id
    """):
        folder = Path(row["archive_folder"])
        group = linked.get(row["notice_id"]) or by_url.get(row["origin_url"])
        if group is None:
            context = archived_context(database, row, folder)
            group = SummaryNotice(context.source, [{"title": context.title, "city": context.city, "region": context.region,
                "announced_date": context.posted.isoformat() if context.posted else "", "url": context.origin_url}])
            standalone.append(group)
        if folder.parts[1] in REGION_CODES:
            group.archive_regions.add(REGION_CODES[folder.parts[1]])
        group.archive_cities.add(folder.parts[2])
        path = settings.data_dir / row["relative_path"]
        result = json.loads(row["result_json"]) if row["result_json"] else {}
        codes = notice_regions(group)
        relevant = not codes or bool(codes.intersection(settings.regions))
        if relevant and (row["parser_version"] or 0) < PARSER_VERSION:
            try:
                result = parse_pdf(read_raw(settings.data_dir, row["raw_sha256"], relative_path=row["relative_path"]))
            except (ValueError, OSError, RuntimeError):
                group.pdf_error = True
                continue
        if path.is_file() and all(existing != path for existing, _ in group.pdfs):
            if relevant and result.get("text_pages") == 0:
                try:
                    approval = read_approval(settings.data_dir, row["raw_sha256"])
                    if (approval and approval["archive_folder"] == folder.as_posix()
                            and approval["official_url"] == row["origin_url"]
                            and (approval["official_url"] or "") == group.url):
                        read_raw(settings.data_dir, row["raw_sha256"], relative_path=row["relative_path"])
                        result = apply_approval(result, approval)
                except (ValueError, OSError, RuntimeError, KeyError, TypeError):
                    group.pdf_error = True
            group.pdfs.append((path, {**result, "raw_sha256": row["raw_sha256"]}))
        elif not path.is_file():
            group.pdf_error = True
    return [*groups.values(), *standalone]


def correction_links(notices: list[SummaryNotice]) -> dict[int, list[SummaryNotice]]:
    originals = {}
    for notice in notices:
        key = (notice.source, re.sub(r"\s+", "", notice.title))
        if (notice.rows[0].get("status") or "").strip() == "정정공고중":
            originals.setdefault(key, []).append(notice)
    counterparts = {}
    for correction in notices:
        if not CORRECTION.match(correction.title):
            continue
        key = (correction.source, re.sub(r"\s+", "", CORRECTION.sub("", correction.title)))
        matches = [notice for notice in originals.get(key, []) if notice.posted and notice.posted < correction.posted]
        if len(matches) == 1:
            counterparts.setdefault(id(matches[0]), []).append(correction)
    return counterparts


def clean(text: str) -> str:
    value = html.escape(" ".join(str(text).split()), quote=False)
    return re.sub(r"([\\|\[\]])", r"\\\1", value)


def official_link(label: str, url: str) -> str:
    try:
        if url and urlsplit(url).scheme in ("http", "https"):
            return f"[{label}]({quote(url, safe=':/?&=%#@+;,_~-')})"
    except ValueError:
        pass
    return f"{label} 미확인"


def pdf_link(path: Path, folder: Path, page: int | None = None) -> str:
    location = quote(relative_pdf(path, folder))
    return f"[PDF {page}쪽]({location}#page={page})" if page else f"[보관 PDF]({location})"


def relative_pdf(path: Path, folder: Path) -> str:
    return Path(os.path.relpath(path, folder)).as_posix()


def pdf_details(path: Path, result: dict, folder: Path, url: str, state: str) -> dict:
    filename = relative_pdf(path, folder)

    def evidence(row: dict) -> dict:
        return {"kind": "reviewed_ocr" if row.get("reviewed_ocr") else "pdf",
                "official_url": url or None, "pdf_path": filename,
                "pdf_page": row["page"], "table": row.get("table"), "row": row.get("row")}

    def rent_term(row: dict) -> dict:
        term = {"complex": row["complex"] or None, "unit_type": row["unit_type"],
                "audience": row["audience"] or None, "audience_state": "available" if row["audience"] else "unconfirmed",
                "deposit_krw": row["deposit_krw"], "monthly_rent_krw": row["monthly_rent_krw"],
                "evidence": evidence(row)}
        if row.get("reviewed_ocr"):
            pages = row["field_pages"]
            term["amounts"] = {
                key: {"state": "available", "evidence": evidence({**row, "page": pages[key]})}
                if key in pages else {"state": "unconfirmed", "evidence": None}
                for key in ("deposit_krw", "monthly_rent_krw")
            }
        return term

    return {
        "state": state, "official_url": url or None, "pdf_path": filename,
        "raw_sha256": result.get("raw_sha256"), "page_count": result.get("page_count"),
        "application_windows": [
            {"start": row["start"], "end": row["end"], "daily_hours": bool(row.get("daily_hours")),
             "evidence": evidence(row)} for row in result.get("application_windows", [])
        ],
        "rent_terms": [rent_term(row) for row in result.get("rent_terms", [])],
        "rent_terms_deferred_evidence": [evidence({"page": page})
                                         for page in result.get("rent_terms_deferred_pages", [])],
    }


def window_status(start: str, end: str, now: datetime) -> str:
    today = now.date().isoformat()
    current = now.replace(tzinfo=None).isoformat(timespec="minutes")
    if (end and end[:10] < today) or (len(end) > 10 and end <= current):
        return "마감"
    if (start and start[:10] > today) or (len(start) > 10 and start > current):
        return "접수 예정"
    if end == today:
        return "오늘 마감 · 시각 미확인"
    return "접수 중" if start and end else "접수 상태 확인 필요"


def show_pdf(lines: list[str], path: Path, result: dict, folder: Path) -> None:
    lines.extend(["", pdf_link(path, folder), ""])
    for window in result.get("application_windows", []):
        clock = " · 일일 접수시간 적용" if window.get("daily_hours") else ""
        label = f"접수 {window['start'].replace('T', ' ')} ~" if window["start"] else "접수 마감"
        if window.get("reviewed_ocr"):
            clock += " · 원문 대조 승인"
        lines.append(f"- {label} **{window['end'].replace('T', ' ')}** "
                     f"· {pdf_link(path, folder, window['page'])}{clock}")
    terms = result.get("rent_terms", [])
    if not terms:
        deferred = result.get("rent_terms_deferred_pages", [])
        if deferred:
            lines.append(f"- 보증금·월세는 계약 시 별도 안내 · {pdf_link(path, folder, deferred[0])}")
            lines.append("- 공급대상 세부 조건 확인 필요")
        else:
            lines.append("- 보증금·월세·공급대상 표 확인 필요")
        return
    lines.extend(["", "| 단지 | 주택형 | 공급대상·적용 구분 | 보증금(원) | 월세(원) | 근거 |", "|---|---|---|---:|---:|---|"])
    for term in terms:
        deposit, rent = (f"{term[key]:,}" if term[key] is not None else "미확인"
                         for key in ("deposit_krw", "monthly_rent_krw"))
        if term.get("reviewed_ocr"):
            links = " · ".join(f"{label} {pdf_link(path, folder, term['field_pages'][key])}"
                               for key, label in (("deposit_krw", "보증금"), ("monthly_rent_krw", "월세"))
                               if key in term["field_pages"])
        else:
            links = pdf_link(path, folder, term["page"])
        lines.append(f"| {clean(term['complex']) or '공고 내 단지'} | {clean(term['unit_type'])} | "
                     f"{clean(term['audience']) or '확인 필요'} | {deposit} | {rent} | {links} |")


def api_date(notice: SummaryNotice, key: str) -> str:
    dates = {row[key] for row in notice.rows if row.get(key)}
    return dates.pop() if len(dates) == 1 else ""


def api_rent_terms(notice: SummaryNotice) -> list[tuple]:
    # Keep the per-unit source link because the API amounts can differ within a notice.
    return list(dict.fromkeys(
        (row.get("complex") or row.get("district") or "단지 미확인", row.get("deposit_krw"),
         row.get("rent_krw"), row["url"])
        for row in notice.rows if row.get("url") and (row.get("deposit_krw") or row.get("rent_krw"))
    ))


def api_rent_lines(terms: list[tuple]) -> list[str]:
    if not terms:
        return []
    lines = ["", "| 단지 | 보증금(원) | 월세(원) | 근거 |", "|---|---:|---:|---|"]
    for complex_name, deposit, rent, url in terms:
        amounts = [f"{value:,}" if value is not None else "확인 필요" for value in (deposit, rent)]
        lines.append(f"| {clean(complex_name)} | {' | '.join(amounts)} | {official_link('API 공급정보', url)} |")
    return lines


def reviewed_application(review: dict, data_dir: Path) -> dict | None:
    window = review.get("application_window", {})
    try:
        start, deadline = window["start"], window["deadline"]
        if any(not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2})?", value) for value in (start, deadline)):
            return None
        if datetime.fromisoformat(start) > datetime.fromisoformat(deadline):
            return None
        evidence = window["evidence"]
        if urlsplit(evidence["official_url"]).scheme != "https":
            return None
        read_raw(data_dir, evidence["sha256"], relative_path=evidence["file"])
    except (KeyError, TypeError, ValueError, OSError):
        return None
    return window


def collected_schedule(schedule: dict, review: dict | None, data_dir: Path) -> tuple[dict | None, list[dict]]:
    """Turn an automatically read schedule into one window, or into stages when each rank has its own dates."""
    windows = [reviewed_application({"application_window": {
        "start": row["start"], "deadline": row["deadline"], "note": schedule["note"],
        "evidence": {**schedule["evidence"], "checked_at": schedule["checked_at"]},
    }}, data_dir) for row in schedule["windows"]]
    if not windows or None in windows:
        return None, []
    if schedule["windows"][0]["scope"]:
        return None, [{**window, "scope": row["scope"]} for window, row in zip(windows, schedule["windows"])]
    window, checked = windows[0], (review or {}).get("application_window", {})
    if checked.get("note") and all(checked.get(key) == window[key] for key in ("start", "deadline")):
        window["note"] = checked["note"]
    return window, []


def collected_details(schedule: dict, data_dir: Path) -> dict | None:
    """Pass on what the page states only while the page it was read from is still stored."""
    details, evidence = schedule.get("details"), schedule["evidence"]
    if not details or not any(details.values()):
        return None
    try:
        read_raw(data_dir, evidence["sha256"], relative_path=evidence["file"])
    except (ValueError, OSError):
        return None
    return {**details, "evidence": {**evidence, "checked_at": schedule["checked_at"]}}


def render_notice(lines: list[str], notice: SummaryNotice, previous: SummaryNotice | None,
                  city: str | None, folder: Path, now: datetime, reviewed_window: dict | None = None,
                  stages: list[dict] | None = None) -> dict:
    localities = [(path, item) for path, result in notice.pdfs for item in result.get("supply_localities", [])
                  if city is None or locality_match(city, item)]
    is_correction = bool(CORRECTION.match(notice.title))
    superseded = (notice.rows[0].get("status") or "") == "정정공고중"
    # A PDF from the same publisher ID may predate an in-place correction.
    current_pdfs = [(path, result) for path, result in notice.pdfs if not superseded
                    and (not is_correction or "정정" in path.name)]
    reference_state = "pre_correction_reference" if superseded else "unconfirmed_pdf_version"
    reference_pdfs = [(path, result, notice.url, reference_state) for path, result in notice.pdfs
                      if (path, result) not in current_pdfs]
    if previous:
        reference_pdfs.extend((path, result, previous.url, "pre_correction_reference") for path, result in previous.pdfs)
    windows = {(window["start"], window["end"]) for _, result in current_pdfs
               for window in result.get("application_windows", [])}
    start, end = api_date(notice, "application_start_date"), api_date(notice, "application_end_date")
    pdf_start, pdf_end = next(iter(windows)) if len(windows) == 1 else ("", "")
    api_days = {row["application_end_date"][:10] for row in notice.rows if row.get("application_end_date")}
    mismatch = len(windows) > 1 or len(api_days) > 1 or bool(pdf_end and end and pdf_end[:10] != end[:10])
    # An API deadline later than the reviewed one means the notice changed after the review.
    extended = bool(reviewed_window) and any(day > reviewed_window["deadline"][:10] for day in api_days)
    reviewed = reviewed_window if reviewed_window and not windows and not extended and (
        reviewed_window.get("resolves_conflict") is True or not end and not mismatch
    ) else None
    if reviewed:
        mismatch = False
        selected_start, selected_end = reviewed["start"], reviewed["deadline"]
    else:
        selected_start, selected_end = pdf_start or start, pdf_end or end
    status = "확인 필요" if mismatch or superseded else window_status(selected_start, selected_end, now)
    stages = stages if stages and not (mismatch or superseded or selected_end) else []
    if stages:
        states = [window_status(stage["start"], stage["deadline"], now) for stage in stages]
        status = states[0] if len(set(states)) == 1 else "순위별 접수 기간"
    if status == "접수 중" and any(window.get("daily_hours") for _, result in current_pdfs
                                   for window in result.get("application_windows", [])):
        status = "접수 기간 중 · 일일 접수시간 확인"
    if localities and end and not mismatch:
        status = "공고 전체 마감" if status == "마감" else "지역별 일정 확인 필요"
    if notice.rows[0].get("status") in ("취소공고", "공고취소", "공고 취소"):
        status = "취소"
    suffix = f" · 목록 게시일 {notice.posted}" if notice.posted else ""
    lines.extend(["", f"#### {clean(notice.title)}", "", f"**{status}**{suffix} · {official_link('공식 공고', notice.url)}", ""])
    if previous:
        lines.append(f"- 정정 전 게시글 · {official_link('원공고', previous.url)}")
    elif superseded or is_correction:
        lines.append("- 정정 이력 · 연결할 원공고 또는 정정본 확인 필요")
    for path, locality in localities:
        lines.append(f"- 공급 지역 · {clean(locality['city'])} {clean(locality['locality'])} "
                     f"· {pdf_link(path, folder, locality['page'])}")
    if mismatch:
        lines.append("- 접수 일정 후보가 여럿이거나 API와 PDF 날짜가 달라 확인 필요")
    if reviewed:
        # An automatically read detail address is a list position that later opens another notice.
        detail = notice.url if reviewed["evidence"].get("checked_at") else reviewed["evidence"]["official_url"]
        lines.append(f"- 접수 · {selected_start} ~ {selected_end} · {official_link('공식 상세', detail)}")
        if reviewed.get("note"):
            lines.append(f"- 접수 참고 · {clean(reviewed['note'])}")
    elif stages:
        lines.extend(f"- {clean(stage['scope'])} 접수 · {stage['start']} ~ {stage['deadline']} · "
                     f"{official_link('공고', notice.url)}" for stage in stages)
        if stages[0]["note"]:
            lines.append(f"- 접수 참고 · {clean(stages[0]['note'])}")
    elif end:
        scope = "공고 전체 마감일" if localities else "마감일"
        lines.append(f"- {scope} · {end} (API, 시각 미확인) · {official_link('공고', notice.url)}")
    elif not windows:
        lines.append("- 마감일 확인 필요")
    api_terms = []
    reason = None
    if not current_pdfs:
        reason = "정정본 PDF 미보관" if is_correction or superseded else "로컬 PDF 미보관"
        if not is_correction and not superseded and notice.pdf_error:
            reason = "보관 PDF 읽기 실패"
        api_terms = [] if is_correction or superseded else api_rent_terms(notice)
        api_lines = api_rent_lines(api_terms)
        pending = "접수 시각·공급대상 확인 필요" if api_lines else "접수 시각·보증금·월세·공급대상 확인 필요"
        lines.append(f"- **{reason}** · {pending}")
        lines.extend(api_lines)
    for path, result in current_pdfs:
        if not end and not result.get("application_windows"):
            lines.append("- PDF에서 접수 일정 미추출")
        show_pdf(lines, path, result, folder)
    for path, result, _, state in reference_pdfs:
        label = "정정 전 PDF 참고" if state == "pre_correction_reference" else "PDF 버전 확인 필요"
        lines.extend(["", f"**{label}** · 현재 공고 조건 확인에는 정정본이 필요합니다."])
        show_pdf(lines, path, result, folder)

    documents = [pdf_details(path, result, folder, notice.url, "current") for path, result in current_pdfs]
    pdf_windows = [window for document in documents for window in document["application_windows"]]
    date_evidence = {"kind": "official_listing" if notice.source in {"gh", "sh_portal"} else "api",
                     "official_url": notice.url or None, "pdf_page": None}
    scoped = bool(localities)
    unusable = mismatch or superseded or status == "취소"
    deadline = None if unusable else selected_end or None
    start_date = None if unusable else selected_start or None
    deadline_evidence = ([row["evidence"] for row in pdf_windows if row["end"] == deadline]
                         if deadline and pdf_end else [])
    if stages and status != "취소":
        deadline_evidence.append({**stages[0]["evidence"], "kind": "official_notice", "pdf_page": None})
    elif deadline and reviewed:
        deadline_evidence.append({**reviewed["evidence"], "kind": "official_notice", "pdf_page": None})
    elif deadline and end:
        deadline_evidence.append(date_evidence)
    api_rents = [
        {"complex": complex_name, "unit_type": None, "audience": None, "audience_state": "unconfirmed",
         "deposit_krw": deposit, "monthly_rent_krw": rent,
         "evidence": {"kind": "api", "official_url": url, "pdf_page": None}}
        for complex_name, deposit, rent, url in api_terms
    ]
    rents = [row for document in documents for row in document["rent_terms"]] + api_rents
    return {
        "title": notice.title, "source": notice.source, "external_id": notice.external_id,
        "posted_date": notice.posted or None,
        "region_codes": sorted(notice_regions(notice) | (notice_regions(previous) if previous else set())),
        "official_url": notice.url or None, "application_status": status,
        "is_correction": is_correction, "previous_official_url": (previous.url or None) if previous else None,
        "application": {
            "start": start_date, "deadline": deadline,
            "state": "available" if deadline else "unconfirmed",
            "scope": "notice" if scoped else "reported_application",
            "precision": ("minute" if len(deadline) > 10 else "date") if deadline else None,
            "evidence": deadline_evidence, "api_start": start or None, "api_deadline": end or None,
            "schedule_conflict": mismatch, "pdf_windows": pdf_windows,
            **({"note": reviewed["note"]} if deadline and reviewed and reviewed.get("note") else {}),
            **({"stages": [{key: stage[key] for key in ("scope", "start", "deadline")} for stage in stages],
                "note": stages[0]["note"]} if stages and status != "취소" else {}),
        },
        "rent_state": "available" if rents else "deferred" if any(
            doc["rent_terms_deferred_evidence"] for doc in documents) else "unconfirmed",
        "rent_terms": rents, "pdf_issue": reason, "current_pdfs": documents,
        "pre_correction_pdfs": [pdf_details(path, result, folder, url, state)
                                for path, result, url, state in reference_pdfs if state == "pre_correction_reference"],
        "unconfirmed_version_pdfs": [pdf_details(path, result, folder, url, state)
                                     for path, result, url, state in reference_pdfs if state == "unconfirmed_pdf_version"],
    }


def priority_week(notices: list[dict], cities: tuple[str, ...], day: date) -> dict:
    monday = day - timedelta(days=day.weekday())
    start, end = monday.isoformat(), (monday + timedelta(days=6)).isoformat()
    matches, unconfirmed = [], []
    for notice in notices:
        if (notice["section"] not in cities or notice["outside_period"] or
                notice["application_status"] == "취소"):
            continue
        application = notice["application"]
        begins, deadline = application["start"], application["deadline"]
        if (begins and begins[:10] > end) or (deadline and deadline[:10] < start):
            continue
        if begins and deadline and application["scope"] != "notice":
            matches.append(notice["official_url"])
        else:
            unconfirmed.append(notice["official_url"])
    return {"start": start, "end": end, "cities": list(cities),
            "matching_official_urls": matches, "unconfirmed_official_urls": unconfirmed}


HOUSING_FACTS = (
    "expected_move_in", "income_criteria", "asset_criteria", "marriage_proof_deadline",
    "premarital_cohabitation", "dual_residence_registration",
)


def pdf_evidence(document: dict, pages: list[int], kind: str = "pdf") -> list[dict]:
    if not pages or any(type(page) is not int or not 1 <= page <= (document["page_count"] or 0) for page in pages):
        raise ValueError("PDF 검토 기록의 쪽 번호가 원본 범위를 벗어났습니다")
    return [{"kind": kind, "official_url": document["official_url"], "pdf_path": document["pdf_path"],
             "pdf_page": page} for page in pages]


def add_reviewed_housing_facts(notices: list[dict], data_dir: Path, cities: tuple[str, ...]) -> None:
    try:
        reviews = json.loads((data_dir / "pdf_reviewed_facts.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        reviews = {}
    if not isinstance(reviews, dict):
        raise ValueError("PDF 검토 기록은 원본 SHA-256을 키로 하는 JSON 객체여야 합니다")
    for notice in notices:
        documents = (*notice["current_pdfs"], *notice["pre_correction_pdfs"], *notice["unconfirmed_version_pdfs"])
        if notice["section"] not in cities and not any(document["raw_sha256"] in reviews for document in documents):
            continue
        facts = {field: [] for field in HOUSING_FACTS}
        for document in documents:
            for field, entries in reviews.get(document["raw_sha256"], {}).items():
                for entry in entries:
                    value = entry["value"]
                    state = document["state"]
                    if value is None:
                        state = "unconfirmed"
                    elif state == "current":
                        state = "verified_in_pdf"
                    evidence = pdf_evidence(document, entry["pages"], "pdf" if value is not None else "pdf_context")
                    facts[field].append({"scope": entry["scope"], "value": value,
                                         "note": entry.get("note"), "document_state": document["state"],
                                         "state": state, "evidence": evidence})
        notice["housing_facts"] = {
            field: {"state": "verified_in_pdf" if any(entry["state"] == "verified_in_pdf" for entry in entries)
                    else "unconfirmed", "entries": entries}
            for field, entries in facts.items()
        }


def reviewed_supply_type(notice: dict, document: dict, review: dict, group: dict) -> dict:
    application = review["application_windows"][group["application"]]
    if "value" in application:
        application_value = application["value"]
    else:
        windows = [window for window in document["application_windows"]
                   if window["evidence"]["pdf_page"] in application["pages"]]
        application_value = ({"start": windows[0]["start"], "deadline": windows[0]["end"],
                              **({"daily_hours": True} if windows[0].get("daily_hours") else {})}
                             if len(windows) == 1 else None)
    selections = group.get("rent_selections")
    if selections is None:
        selections = [{"unit_type": unit_type, "rate_band": band, "published_audience": audience}
                      for band, audience in group.get("rent_audiences", {}).items()
                      for unit_type in review["unit_groups"][group["track"]]]
    rent_rows = []
    for selection in selections:
        published_unit = selection.get("published_unit_type", selection["unit_type"])
        matches = [row for row in document["rent_terms"] if row["unit_type"] == published_unit
                   and row["audience"] == selection["published_audience"] and row["evidence"]["pdf_page"] == review["rent_page"]]
        term = matches[0] if len(matches) == 1 else None
        rent_rows.append({**selection, "state": "verified_in_pdf" if term else "unconfirmed",
                          "deposit_krw": term["deposit_krw"] if term else None,
                          "monthly_rent_krw": term["monthly_rent_krw"] if term else None,
                          "evidence": pdf_evidence(document, [review["rent_page"]]) if term else []})

    eligibility = group["eligibility"]
    housing_facts = notice["housing_facts"]
    facts = {}
    for field in HOUSING_FACTS:
        scope = group.get("fact_scopes", {}).get(field, review.get("fact_scopes", {}).get(field))
        entry = next((entry for entry in housing_facts[field]["entries"] if entry["scope"] == scope
                      and entry["document_state"] == "current" and entry["evidence"][0]["pdf_path"] == document["pdf_path"]), None)
        facts[field] = entry or {"state": "unconfirmed", "value": None, "evidence": []}

    rent_rule = group.get("rent_rule")
    return {
        "id": group["id"], "track": group["track"], "audience": group["audience"],
        "locality": review["locality"], "priority": group.get("priority"),
        "supply_evidence": pdf_evidence(document, group["supply_pages"]),
        "application": {"state": "verified_in_pdf" if application_value else "unconfirmed",
                        "start": application_value["start"] if application_value else None,
                        "deadline": application_value["deadline"] if application_value else None,
                        **({"daily_hours": True} if application_value and application_value.get("daily_hours") else {}),
                        "channel": application["channel"],
                        "evidence": pdf_evidence(document, application["pages"], "pdf" if application_value else "pdf_context")},
        "rent": {"state": "verified_in_pdf" if rent_rows and all(row["state"] == "verified_in_pdf" for row in rent_rows)
                 else "unconfirmed", "base_terms": rent_rows,
                 "rule": {"value": rent_rule["value"], "evidence": pdf_evidence(document, rent_rule["pages"])}
                 if rent_rule else None},
        "eligibility": {"requirements": [{"text": rule["text"], "evidence": pdf_evidence(document, rule["pages"])}
                                         for rule in eligibility], **facts},
    }


def add_reviewed_supply_types(notices: list[dict], data_dir: Path) -> None:
    try:
        reviews = json.loads((data_dir / "pdf_reviewed_supply_types.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    for notice in notices:
        if "housing_facts" not in notice:
            continue
        groups = []
        for document in notice["current_pdfs"]:
            review = reviews.get(document["raw_sha256"])
            if review and review["official_url"] == notice["official_url"]:
                groups.extend(reviewed_supply_type(notice, document, review, group) for group in review["groups"])
        if groups:
            notice["supply_types"] = groups


def write_daily_summary(database: sqlite3.Connection, settings: CollectionSettings, now: datetime) -> Path:
    day = now.date()
    folder = settings.data_dir / "reports"
    output = folder / f"{day.isoformat()}_공고요약.md"
    regions = [code for code in REGION_NAMES if code in settings.regions]
    regions += [code for code in settings.regions if code not in REGION_NAMES]
    cities = tuple(name for name in settings.priority_cities if name not in REGION_CODES)
    regions.sort(key=lambda code: (settings.priority_cities.index(REGION_NAMES[code])
                                   if REGION_NAMES.get(code) in settings.priority_cities else len(settings.priority_cities)))
    title = "·".join(REGION_NAMES.get(code, code) for code in regions)
    lines = [f"# {title} 공고 일일 요약", "",
             f"기준일 {day} KST · 게시일 범위 {settings.start} ~ {settings.end}", "",
             "보증금·월세의 근거는 각 행의 PDF 쪽 또는 API 공급정보에 표시합니다. 공급대상별 예외와 신청자격은 공고 본문을 확인하세요.", ""]
    notices = load_notices(database, settings)
    replacements = correction_links(notices)
    previous = {id(change): notice for notice in notices for change in replacements.get(id(notice), [])}
    start, end = settings.start.isoformat(), settings.end.isoformat()
    sections = {city: ([], []) for city in settings.priority_cities}
    sections.update({REGION_NAMES.get(code, code): ([], []) for code in regions})
    unknown = "지역 확인 필요"
    coverage = set(regions)
    known_cities = {}
    for notice in notices:
        for code in notice_regions(notice):
            known_cities.setdefault(code, set()).update(notice_cities(notice))
    for notice in notices:
        if id(notice) in replacements or not is_housing_notice(notice):
            continue
        original = previous.get(id(notice))
        codes = notice_regions(notice)
        if original:
            codes.update(notice_regions(original))
        if codes and not codes.intersection(coverage):
            continue
        rows = notice.rows + (original.rows if original else [])
        pdfs = notice.pdfs + (original.pdfs if original else [])
        priority = next((city for city in cities if city in notice.archive_cities
                         or (original and city in original.archive_cities)
                         or any(city_match(city, row) for row in rows)
                         or any(locality_match(city, item) for _, result in pdfs
                                for item in result.get("supply_localities", []))), None)
        region = next((REGION_NAMES.get(code, code) for code in regions if code in codes), unknown)
        recent = start <= notice.posted <= end or bool(original and start <= original.posted <= end)
        if recent or pdfs:
            groups = sections.setdefault(priority or region, ([], []))
            groups[0 if recent else 1].append(notice)
    review_path = settings.data_dir / "official_notice_reviews.json"
    try:
        notice_reviews = json.loads(review_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        notice_reviews = {}
    schedules = load_schedules(settings.data_dir)
    results = []
    for name, (recent, archived) in sections.items():
        lines.extend([f"## {clean(name)}", ""])
        city = name if name in cities else None
        for outside_period, label, group in ((False, "조회 기간 내 공고", recent), (True, "기간 밖 보관 PDF", archived)):
            lines.extend([f"### {label} ({len(group)}건)", ""])
            for notice in sorted(group, key=lambda item: (item.posted, item.title), reverse=True):
                review = notice_reviews.get(notice.source, {}).get(notice.external_id)
                if review and review.get("official_url") != notice.url:
                    review = None
                schedule = schedules.get(notice.external_id) if notice.source == "sh_portal" else None
                details = None
                if schedule:
                    # The page is read again on every run, so an older review by hand never replaces it.
                    current = (schedule["official_url"], schedule["title"]) == (notice.url, notice.title)
                    window, stages = (collected_schedule(schedule, review, settings.data_dir) if current else (None, []))
                    details = collected_details(schedule, settings.data_dir) if current else None
                else:
                    window, stages = reviewed_application(review, settings.data_dir) if review else None, []
                facts = render_notice(lines, notice, previous.get(id(notice)), city, folder, now, window, stages)
                related = [item for item in (notice, previous.get(id(notice))) if item]
                places = set().union(*(notice_cities(item) | titled_cities(item, known_cities) for item in related))
                results.append({"section": name, "cities": sorted(places), "outside_period": outside_period, **facts,
                                **({"notice_details": details} if details else {})})
            lines.append("")
    runs = report(database, day)["runs"]
    failed = [run for run in runs if run["status"] in ("partial", "failed", "interrupted")]
    lines.extend(["## 수집 상태", "", f"당일 기록 {len(runs)}건 · 부분·실패·중단 {len(failed)}건"])
    for run in failed:
        lines.append(f"- {run['source_code']} · 실행 {run['id']} · {run['status']}")
    add_reviewed_housing_facts(results, settings.data_dir, settings.priority_cities)
    add_reviewed_supply_types(results, settings.data_dir)
    for notice in results:
        review = notice_reviews.get(notice["source"], {}).get(notice["external_id"])
        if review and review["official_url"] == notice["official_url"]:
            notice["official_notice_review"] = review
    payload = {
        "schema_version": 1, "date": day.isoformat(), "timezone": "Asia/Seoul",
        "posting_period": {"start": start, "end": end}, "notices": results,
        "priority_week": priority_week(results, settings.priority_cities, day),
        "collection": {"run_count": len(runs), "incomplete_runs": [
            {"id": run["id"], "source": run["source_code"], "status": run["status"]} for run in failed]},
    }
    folder.mkdir(parents=True, exist_ok=True)
    write_report_file(output.with_suffix(".json"), json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    write_report_file(output, "\n".join(lines) + "\n")
    return output


def write_report_file(output: Path, content: str) -> None:
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(content)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
