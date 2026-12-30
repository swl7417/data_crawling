"""서울주거포털 상세에서 SH 공고의 접수 일정을 읽는다. 확실하지 않으면 값을 만들지 않는다."""
import json
import os
import re
import sqlite3
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.parse import parse_qs, urljoin, urlsplit

from pdis.housing.notice_identity import sh_url_key
from pdis.housing.sources.public_api import NoticeRecord
from pdis.public_notices import SH_LIST, SH_MIRROR
from pdis.public_pdf import PublicWebSession
from pdis.storage.database import register_raw, utc_timestamp
from pdis.storage.raw import read_raw, save_raw

SCHEDULE_FILE = "sh_schedules.json"
VIEW_PATH = urlsplit(SH_LIST).path.replace("/list", "/view")
BLOCKS = {"p", "div", "br", "li", "tr", "td", "th", "dt", "dd", "h1", "h2", "h3", "h4", "h5"}
HEADING = re.compile(r"^[■□]\s*")
BULLET = re.compile(r"^[■□○Οo\-*:·]\s*")
APPLICATION = re.compile(r"접수|청약|신청기간|신청일")
OTHER_DATES = re.compile(r"서류|발표|계약|심사|제출|공고일|모집공고|결과|순위확인서|입주기간|문의|취소|변경")
RANK = re.compile(r"\d(?:\s*[·,~]\s*\d)*\s*순위")
DAY = r"(?:(20\d\d)\s*\.\s*)?(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*(?:\(\s*([월화수목금토일])\s*\))?"
CLOCK = r"(?:(오전|오후)\s*)?(\d{1,2})\s*(?::\s*(\d\d)|시(?!\s*이후)(?:\s*(\d\d)\s*분)?)"
TILDE = r"\s*[~∼～]\s*"
PERIOD = re.compile(rf"{DAY}\s*(?:{CLOCK})?{TILDE}(?:{DAY}\s*(?:{CLOCK})?|{CLOCK})")
UNTIL = re.compile(rf"{TILDE}{CLOCK}")
WEEKDAYS = "월화수목금토일"
CHANNEL = re.compile(r"인터넷|방문|등기우편")
CHANNEL_LIMIT = re.compile(r"불가|한하여|만 가능|소인|점심시간\s*제외")
SEE_NOTICE = re.compile(r"공고문.{0,20}(?:참조|참고|확인)")


class DetailLinks(HTMLParser):
    """The list keeps each detail address in an HTML comment beside the SH link of the same row."""

    def __init__(self) -> None:
        super().__init__()
        self.links: dict[str, str] = {}
        self.detail: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.detail = None
        elif tag == "a":
            address = urljoin(SH_LIST, dict(attrs).get("href") or "")
            parsed = urlsplit(address)
            if f"{parsed.scheme}://{parsed.netloc}" == SH_MIRROR and parsed.path == VIEW_PATH and (
                parse_qs(parsed.query).get("seq", [""])[0].isdigit()
            ):
                self.detail = address
            elif self.detail and (key := sh_url_key(address)):
                self.links[key] = self.detail

    def handle_comment(self, data):
        # The comment markup is balanced, so a nested parser can read its anchor.
        nested = DetailLinks()
        nested.feed(data)
        self.detail = nested.detail or self.detail


class DetailText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s", " ", data))


def detail_links(raw: bytes) -> dict[str, str]:
    parser = DetailLinks()
    parser.feed(raw.decode("utf-8-sig", errors="replace"))
    return parser.links


def text_lines(raw: bytes) -> list[str]:
    parser = DetailText()
    parser.feed(raw.decode("utf-8-sig", errors="replace"))
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    return [line for line in lines if line]


def is_same_notice(lines: list[str], title: str, posted: str) -> bool:
    """Detail numbers are list positions, so a page must show the title and date of the listed notice."""
    try:
        boundary = lines.index("상세 정보")
    except ValueError:
        return False
    header = lines[:boundary]
    fields = {label: value for label, value in zip(header, header[1:]) if label in ("제목", "공고일")}
    if "".join(fields.get("제목", "").split()) != "".join(title.split()):
        return False
    # The detail registration day can precede the announcement date shown in the list.
    body_dates = [match[1] for line in lines[boundary + 1:]
                  if (match := re.match(r"^[■○□\s]*(?:모집\s*)?공고일\s*[:：]\s*(.+)", line))]
    expected = tuple(map(int, posted.split("-")))
    for candidate in [fields.get("공고일", ""), *body_dates]:
        shown = re.match(r"^(20\d{2})\s*[.년-]\s*(\d{1,2})\s*[.월-]\s*(\d{1,2})(?!\d)", candidate)
        if shown and tuple(map(int, shown.groups())) == expected:
            return True
    return False


def read_day(year: str | None, month: str, day: str, weekday: str | None, default_year: int | None = None) -> date:
    if year is None and default_year is None:
        raise ValueError("접수 연도가 없습니다")
    value = date(int(year or default_year), int(month), int(day))
    if weekday and WEEKDAYS[value.weekday()] != weekday:
        raise ValueError("접수 날짜와 요일이 맞지 않습니다")
    return value


def read_clock(half: str | None, hour: str | None, minute: str | None, spoken_minute: str | None) -> str:
    if hour is None:
        return ""
    number = int(hour)
    if half:
        if not 1 <= number <= 12:
            raise ValueError("오전·오후 접수 시각을 읽지 못했습니다")
        number = number % 12 + (12 if half == "오후" else 0)
    value = f"{number:02d}:{minute or spoken_minute or '00'}"
    datetime.strptime(value, "%H:%M")
    return value


def read_period(text: str) -> tuple[str, str] | None:
    """Return the start and deadline at the beginning of the text, or None when it has no period."""
    match = PERIOD.match(text)
    if match is None:
        return None
    parts = match.groups()
    first = read_day(*parts[0:4])
    opens = read_clock(*parts[4:8])
    if parts[9]:
        last = read_day(*parts[8:12], default_year=first.year)
        closes = read_clock(*parts[12:16])
    else:
        last, closes = first, read_clock(*parts[16:20])
    if until := UNTIL.match(text, match.end()):
        # "1.12 ~ 1.13 10:00 ~ 17:00" states daily hours after the dates.
        if opens or not closes:
            raise ValueError("접수 기간의 형식을 읽지 못했습니다")
        opens, closes = closes, read_clock(*until.groups())
    start = f"{first}T{opens}" if opens else str(first)
    deadline = f"{last}T{closes}" if closes else str(last)
    if last < first or (first == last and opens and closes and opens >= closes):
        raise ValueError("접수 종료가 시작보다 빠릅니다")
    return start, deadline


def parse_schedule(lines: list[str]) -> dict:
    """Read application periods. Raise ValueError when the page does not state them unambiguously."""
    section = ""
    general, visits, stages = [], [], []
    conditional = False
    for line in lines:
        heading = bool(HEADING.match(line))
        body = BULLET.sub("", line)
        found = re.search(DAY, body)
        label = body[:found.start()] if found else body
        if heading:
            section = re.split(r"[:：]", label)[0]
        if "후순위" in line and "진행하지 않" in line:
            conditional = True
        context = label if heading else f"{section} {label}"
        if not found or not APPLICATION.search(context) or OTHER_DATES.search(context):
            continue
        # Prose that mentions a date is not a schedule row.
        name = label.strip(" :：[]").strip()
        if len(name) > 20:
            continue
        period = read_period(body[found.start():])
        if period is None:
            # Signature dates and postmark notes do not claim to be a period.
            if re.search(r"불가|소인", body) or not re.search(r"[~∼～]|까지", body[found.end():]):
                continue
            raise ValueError("접수 기간의 형식을 읽지 못했습니다")
        if rank := RANK.search(name):
            stages.append((re.sub(r"\s+", "", rank[0]), *period))
        elif "방문" in name:
            visits.append(period)
        else:
            general.append(period)
    general, visits, stages = (list(dict.fromkeys(rows)) for rows in (general, visits, stages))
    if stages:
        if general or len({scope for scope, *_ in stages}) != len(stages):
            raise ValueError("접수 일정이 여러 개라 하나로 정하지 못했습니다")
        stages.sort(key=lambda row: (row[1], row[2]))
        note = "선순위 접수 결과에 따라 후순위는 접수하지 않을 수 있음" if conditional else ""
        return {"windows": [dict(zip(("scope", "start", "deadline"), row)) for row in stages], "note": note}
    main = general or visits
    if not main:
        raise ValueError("접수 기간을 찾지 못했습니다")
    if len(main) != 1 or len(visits) > 1:
        raise ValueError("접수 일정이 여러 개라 하나로 정하지 못했습니다")
    note = ""
    if general and visits and visits != general:
        note = "방문 접수는 " + " ~ ".join(value.replace("T", " ") for value in visits[0])
    elif not general:
        note = "방문 접수"
    return {"windows": [{"scope": None, "start": main[0][0], "deadline": main[0][1]}], "note": note}


def parse_details(lines: list[str]) -> dict:
    """Quote who may apply, how many homes are offered and how to apply. What the page leaves out stays empty."""
    body = lines[lines.index("상세 정보") + 1:] if "상세 정보" in lines else []
    if "목록" in body:  # the button below the text; the page footer follows it
        body = body[:body.index("목록")]
    eligibility, supply, channels, notes = [], [], [], []
    section = ""
    for line in body:
        text = BULLET.sub("", line)
        label, _, value = (part.strip() for part in re.sub("：", ":", text).partition(":"))
        if heading := bool(HEADING.match(line)):
            section = label
        if section == "신청자격":
            quoted = value if heading else text
            if quoted and "문의" not in label and not SEE_NOTICE.search(quoted):
                eligibility.append(quoted)
            continue
        if re.fullmatch(r"공급\s*호수", label) and value:
            supply.append(value)
        if label == "신청방법" and value and len(value) <= 40:
            channels.append(value)
        if OTHER_DATES.search(section):
            continue
        if found := re.search(DAY, label):
            label = label[:found.start()]
        if (len(label) <= 20 and "불가" not in label and APPLICATION.search(label)
                and not OTHER_DATES.search(label)):
            channels.extend(CHANNEL.findall(label))
        if (APPLICATION.search(section) and CHANNEL.search(text) and CHANNEL_LIMIT.search(text)
                and len(text) <= 120):
            notes.append(text.lstrip("→※ "))
    supply = list(dict.fromkeys(supply))
    return {"eligibility": eligibility, "supply": supply[0] if len(supply) == 1 else None,
            "channels": list(dict.fromkeys(channels)), "channel_notes": list(dict.fromkeys(notes))}


def load_schedules(data_dir: Path) -> dict:
    try:
        return json.loads((data_dir / SCHEDULE_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_schedules(data_dir: Path, schedules: dict) -> None:
    temporary = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=data_dir, prefix=".schedule-",
                                delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(schedules, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(data_dir / SCHEDULE_FILE)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def collect_sh_schedules(
    database: sqlite3.Connection, data_dir: Path, run_id: int, records: list[NoticeRecord],
    session: PublicWebSession, today: date, *, pause: float = 1.0,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Check each open notice once and return (title, result) rows with the titles that could not be fetched."""
    links = {}
    for (digest,) in database.execute(
        "SELECT raw_sha256 FROM api_fetch_attempt WHERE run_id = ? ORDER BY page_number", (run_id,),
    ).fetchall():
        links.update(detail_links(read_raw(data_dir, digest)))
    schedules = load_schedules(data_dir)
    results, failed, requested = [], [], False
    for record in records:
        title, saved = record.fields["title"], schedules.get(record.external_id)
        if saved and saved["title"] == title and saved["windows"] and all(
            window["deadline"][:10] < today.isoformat() for window in saved["windows"]
        ):
            continue
        address = links.get(record.external_id)
        try:
            if address is None:
                raise ValueError("목록에서 상세 주소를 찾지 못했습니다")
            if requested:
                sleep(pause)
            requested = True
            raw, _ = session.fetch(address, 4 * 1024 * 1024)
            lines = text_lines(raw)
            if not is_same_notice(lines, title, record.fields["announced_date"]):
                raise ValueError("상세의 공고명이나 게시일이 목록과 다릅니다")
            digest, path = save_raw(data_dir, raw)
        except (ValueError, OSError) as error:
            # The last verified schedule stays in use.
            failed.append(title)
            results.append((title, f"상세 확인 실패 · {error if isinstance(error, ValueError) else type(error).__name__}"))
            continue
        with database:
            register_raw(database, digest, path, len(raw))
        try:
            schedule = {**parse_schedule(lines), "issue": None}
        except ValueError as error:
            schedule = {"windows": [], "note": "", "issue": str(error)}
        schedules[record.external_id] = {
            "title": title, "official_url": record.fields["url"], "checked_at": utc_timestamp(), **schedule,
            "details": parse_details(lines),
            "evidence": {"official_url": address, "file": path, "sha256": digest, "pdf_page": None},
        }
        results.append((title, f"미확인 · {schedule['issue']}" if schedule["issue"] else ", ".join(
            f"{window['scope'] or '접수'} {window['start']} ~ {window['deadline']}" for window in schedule["windows"])))
    if requested:
        save_schedules(data_dir, schedules)
    return results, failed
