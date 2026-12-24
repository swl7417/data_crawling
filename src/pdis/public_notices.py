import json
import re
import sqlite3
from dataclasses import dataclass, replace
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from pdis.attachment_archive import archive_pdf, context_for_notice
from pdis.housing.notice_identity import gh_url_key, sh_url_key
from pdis.housing.pdf_notice import PARSER_VERSION
from pdis.housing.sources.public_api import NoticeRecord, ResponseError
from pdis.pdf_inbox import title_key
from pdis.public_pdf import MAX_PDF_BYTES, PdfLinks, PublicWebSession
from pdis.storage.database import finish_run, get_run, register_raw, start_run, utc_timestamp
from pdis.storage.notices import LocatedNotice, save_notices
from pdis.storage.raw import read_raw, save_raw

GH_HOST = "https://apply.gh.or.kr"
SH_MIRROR = "https://housing.seoul.go.kr"
SH_LIST = f"{SH_MIRROR}/site/main/sh/publicLease/list"
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class Board:
    name: str
    source: str
    provider: str
    url: str
    section: str = ""

    def page_url(self, number: int) -> str:
        query = {"pageIndex": number} if self.section else {"supplyType": "publicLease", "cp": number}
        return f"{self.url}?{urlencode(query)}"


BOARDS = (
    Board("GH 임대주택", "gh", "경기주택도시공사", f"{GH_HOST}/sb/sr/sr7150/selectPbancRentHouseList.do", "7150"),
    Board("GH 매입임대", "gh", "경기주택도시공사", f"{GH_HOST}/sb/sr/sr7155/selectPbancRentHouseList.do", "7155"),
    Board("SH 서울주거포털", "sh_portal", "서울주택도시개발공사", SH_LIST),
)
BOARD_BY_NAME = {board.name: board for board in BOARDS}
WEB_SOURCES = {board.source for board in BOARDS}


class NoticeRows(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[list[str], list[dict]]] = []
        self.cells: list[list[str]] | None = None
        self.links: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells, self.links = [], []
        elif tag == "td" and self.cells is not None:
            self.cells.append([])
        elif tag == "a" and self.cells is not None:
            self.links.append(dict(attrs))

    def handle_data(self, data):
        if self.cells:
            self.cells[-1].append(data)

    def handle_endtag(self, tag):
        if tag == "tr" and self.cells is not None:
            self.rows.append(([" ".join(" ".join(cell).split()) for cell in self.cells], self.links))
            self.cells = None


def board_record(board: Board, cells: list[str], links: list[dict]) -> NoticeRecord | None:
    if len(cells) < 5:
        return None
    if board.section:
        link = next((item for item in links if item.get("data-pbancno")), None)
        dates = [part for cell in cells[4:] for part in cell.split() if DAY.fullmatch(part)]
        if link is None or not dates:
            return None
        url = f"{GH_HOST}/sb/sr/sr{board.section}/selectPbancDetailView.do?" + urlencode({
            "pbancKndCd": link.get("data-pbanckndcd") or "", "pbancNo": link["data-pbancno"],
        })
        identity = gh_url_key(url)
        posted = dates[0]
        end = dates[1] if len(dates) > 1 else None
        region, district = "경기도", cells[3]
    else:
        url = next((urljoin(SH_MIRROR, item.get("href") or "") for item in links
                    if sh_url_key(urljoin(SH_MIRROR, item.get("href") or ""))), "")
        identity = sh_url_key(url)
        posted, end = cells[3], None  # The mirror lists announcement and result dates.
        region, district = "서울", None
    if not identity or not DAY.fullmatch(posted):
        return None
    try:
        date.fromisoformat(posted)
        if end:
            date.fromisoformat(end)
    except ValueError:
        raise ResponseError("공개 목록에서 유효하지 않은 날짜를 받았습니다") from None
    return NoticeRecord(identity, "", {
        "title": cells[2], "provider": board.provider, "category": cells[1], "region": region,
        "district": district, "url": url, "announced_date": posted, "application_end_date": end,
    })


def parse_board(board: Board, raw: bytes, *, page_number: int | None = None) -> tuple[list[NoticeRecord], int | None]:
    html = raw.decode("utf-8-sig")
    table = NoticeRows()
    table.feed(html)
    records = [record for cells, links in table.rows if (record := board_record(board, cells, links))]
    page = re.search(r"페이지\s*:\s*<b[^>]*>\s*(\d+)\s*</b>\s*/\s*(\d+)", html) if board.section else None
    if not records or (board.section and page is None):
        raise ResponseError("공개 목록에서 공고 행 또는 페이지를 확인할 수 없습니다")
    if page and page_number is not None and int(page[1]) != page_number:
        raise ResponseError("공개 목록이 요청한 페이지를 반환하지 않았습니다")
    return records, int(page[2]) if page else None


def recruitment(record: NoticeRecord) -> bool:
    title = re.sub(r"\s+", "", record.fields["title"])
    return "모집" in title and any(phrase in title for phrase in (
        "입주자", "입주대상자", "예비자",
    )) and not any(phrase in title for phrase in ("당첨자발표", "당첨자및예비자발표", "서류심사대상자", "일반매각"))


def myhome_matches(database: sqlite3.Connection, board: Board) -> tuple[set[str], set[tuple[str, str]]]:
    prefix = "경기주택도시공사" if board.section else "서울주택도시"
    keys, titles = set(), set()
    for (body,) in database.execute(
        """
        SELECT DISTINCT v.content_json FROM notice n JOIN notice_version v ON n.id = v.notice_id
        WHERE n.source_code = 'myhome' AND v.version_number = (
            SELECT MAX(other.version_number) FROM notice_version other
            WHERE other.notice_id = v.notice_id AND other.unit_id = v.unit_id
        )
        """
    ):
        row = json.loads(body)
        url = row.get("publisher_url") or ""
        try:
            key = gh_url_key(url) if board.section else sh_url_key(url)
        except ValueError:
            key = None
        if key:
            keys.add(key)
        provider = row.get("provider") or ""
        if key or prefix in provider or provider == ("GH" if board.section else "SH"):
            titles.add((title_key(row.get("title") or ""), row.get("announced_date") or ""))
    return keys, titles


def save_board_page(
    database: sqlite3.Connection, data_dir: Path, run_id: int, page: int, raw: bytes,
) -> None:
    digest, path = save_raw(data_dir, raw)
    with database:
        register_raw(database, digest, path, len(raw))
        database.execute(
            """
            INSERT INTO api_fetch_attempt (run_id, page_number, attempt_number, attempted_at, result_code, raw_sha256)
            VALUES (?, ?, 1, ?, 'html', ?)
            """,
            (run_id, page, utc_timestamp(), digest),
        )


def collect_board(
    database: sqlite3.Connection, data_dir: Path, board: Board, start: date, end: date, max_pages: int,
    session: PublicWebSession,
) -> tuple[dict, list[NoticeRecord]]:
    query = json.dumps({"board": board.name, "start": str(start), "end": str(end), "max_pages": max_pages})
    run_id = start_run(
        database, source_code=board.source, query_json=query, source_details=(board.provider, board.url),
    )
    located = {}
    seen = set()
    try:
        for number in range(1, max_pages + 1):
            raw, _ = session.fetch(board.page_url(number), 4 * 1024 * 1024)
            save_board_page(database, data_dir, run_id, number, raw)
            records, last = parse_board(board, raw, page_number=number)
            ids = frozenset(record.external_id for record in records)
            if ids in seen:
                raise ResponseError("공개 목록에서 같은 페이지가 반복됐습니다")
            seen.add(ids)
            dates = []
            for position, record in enumerate(records, 1):
                posted = date.fromisoformat(record.fields["announced_date"])
                dates.append(posted)
                if start <= posted <= end and recruitment(record):
                    located.setdefault(record.external_id, LocatedNotice(record, number, 1, position))
            if number == last or all(posted < start for posted in dates):
                save_notices(database, run_id, board.source, list(located.values()), 0)
                break
        else:
            raise ResponseError("페이지 한도까지 조회했지만 기간 끝을 확인하지 못했습니다")
    except KeyboardInterrupt:
        with database:
            finish_run(database, run_id, "interrupted", error="stopped by keyboard interrupt")
        raise
    except (ValueError, OSError, sqlite3.Error) as error:
        reason = str(error) if isinstance(error, ValueError) else type(error).__name__
        with database:
            finish_run(database, run_id, "partial" if seen else "failed", error=reason)
    return get_run(database, run_id), [item.record for item in located.values()]


def replay_board(database: sqlite3.Connection, data_dir: Path, original: dict) -> dict:
    board = BOARD_BY_NAME[json.loads(original["query_json"])["board"]]
    pages = database.execute(
        "SELECT raw_sha256 FROM api_fetch_attempt WHERE run_id = ? ORDER BY page_number", (original["id"],),
    ).fetchall()
    if not pages:
        raise ValueError("보관된 공개 목록 원본이 없습니다")
    total = sum(len(parse_board(board, read_raw(data_dir, page[0]))[0]) for page in pages)
    return {"run_id": original["id"], "source": board.source, "parsed_pages": len(pages), "normalized_records": total}


def collect_gh_attachment(
    database: sqlite3.Connection, data_dir: Path, record: NoticeRecord, session: PublicWebSession,
) -> str:
    origin = record.fields["url"]
    raw, encoding = session.fetch(origin, 4 * 1024 * 1024)
    links = PdfLinks()
    links.feed(raw.decode(encoding, errors="replace"))
    section, _, number = record.external_id.split(":")
    candidates = {}
    for link, label in links.links.items():
        address = urljoin(origin, link)
        parsed = urlsplit(address)
        filename = re.search(r"(.+?\.pdf)\b", label, flags=re.IGNORECASE)
        if filename and parsed.netloc == "apply-cdn.gh.or.kr" and parsed.scheme == "https" and (
            parsed.path == f"/sr/sr{section}/selectFileDown.do"
            and parse_qs(parsed.query).get("pbancNo") == [number]
        ):
            name = re.sub(r"\s+", "", filename[1])
            if "공고" in name and not any(word in name for word in ("포스터", "정정사항", "요약", "신청서")):
                candidates[address] = filename[1]
    if not candidates or len(set(candidates.values())) != 1:
        return "확인 대기"
    address, filename = next(iter(candidates.items()))
    existing = database.execute(
        """
        SELECT a.archive_folder, r.relative_path, a.raw_sha256
        FROM notice_attachment a JOIN raw_artifact r ON r.sha256 = a.raw_sha256
        JOIN pdf_extraction p ON p.raw_sha256 = a.raw_sha256 AND p.parser_version = ?
        WHERE a.file_url = ? ORDER BY a.id LIMIT 1
        """,
        (PARSER_VERSION, address),
    ).fetchone()
    if existing is not None:
        folder, original, digest = existing
        output = data_dir / folder / "02_추출"
        suffix = f"{digest[:12]}-v{PARSER_VERSION}"
        if all((output / f"{label}-{suffix}.{extension}").is_file()
               for label, extension in (("검토요약", "md"), ("추출", "json"))):
            read_raw(data_dir, digest, relative_path=original)
            return "기존"
    context = context_for_notice(database, "gh", record.external_id, record.fields["district"] or "시군구 미확인")
    raw, _ = session.fetch(address, MAX_PDF_BYTES)
    for alternate in candidates:
        if alternate != address:
            content, _ = session.fetch(alternate, MAX_PDF_BYTES)
            if content != raw:
                return "확인 대기"
    result = archive_pdf(database, data_dir, replace(context, file_url=address), filename, raw, reuse_registered=True)
    return "기존" if result["reused"] else "보관"
