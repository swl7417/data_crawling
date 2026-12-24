import re
import sqlite3
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from pdis.attachment_archive import AttachmentContext, archive_pdf
from pdis.pdf_inbox import first_page_text, posted_dates
from pdis.public_pdf import MAX_PDF_BYTES, PublicWebSession

MSS = "https://www.mss.go.kr"
BOARD = "/site/gyeonggi/ex/bbs/"
BOARD_ID = "323"
HTML_LIMIT = 4 * 1024 * 1024


class MssResults(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.posts: dict[str, str] = {}
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("name") in {"regSdt", "regEdt", "searchKey"}:
            self.fields[attrs["name"]] = attrs.get("value", "")
        if tag == "tr":
            link = re.match(r"doBbsFView\('323','(\d+)',", attrs.get("onclick") or "")
            if link:
                self.posts[link[1]] = (attrs.get("title") or "").strip()


class MssAttachments(HTMLParser):
    def __init__(self, post_id: str) -> None:
        super().__init__()
        self.post_id = post_id
        self.links: dict[str, str] = {}
        self.filename = ""
        self.reading_name = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "span" and "name" in (attrs.get("class") or "").split():
            self.filename = ""
            self.reading_name = True
        if tag == "a" and self.filename:
            address = urljoin(MSS, attrs.get("href") or "")
            url = urlsplit(address)
            if (url.scheme, url.netloc, url.path) != ("https", "www.mss.go.kr", "/common/board/Download.do"):
                return
            fields = parse_qs(url.query)
            stored = fields.get("streFileNm", [""])[0]
            filename = re.search(r"^(.+?\.pdf)\b", self.filename.strip(), re.IGNORECASE)
            if filename and stored.lower().endswith(".pdf") and (
                fields.get("bcIdx") == [self.post_id] and fields.get("cbIdx") == [BOARD_ID]
            ):
                name = re.sub(r"\s+", "", filename[1])
                if "광명도시공사" in name and "입주자모집공고" in name:
                    self.links[address] = filename[1]

    def handle_endtag(self, tag):
        if tag == "span":
            self.reading_name = False

    def handle_data(self, data):
        if self.reading_name:
            self.filename += data


def read_html(session: PublicWebSession, url: str) -> str:
    raw, encoding = session.fetch(url, HTML_LIMIT)
    return raw.decode(encoding, errors="replace")


def find_posts(session: PublicWebSession, start: date, end: date, max_pages: int) -> tuple[dict[str, str], bool]:
    fields = {"regSdt": f"{start:%Y%m%d}", "regEdt": f"{end:%Y%m%d}", "searchKey": "광명"}
    query = {"cbIdx": BOARD_ID, "tgtTypeCd": "SUB_CONT", **fields}
    entries = {}
    for page in range(1, max_pages + 1):
        html = read_html(session, f"{MSS}{BOARD}List.do?{urlencode(dict(query, pageIndex=page))}")
        index = re.search(r"현재\s*페이지\s*:\s*<b>\s*([\d,]+)\s*</b>\s*/\s*([\d,]+)", html)
        count = re.search(r"전체\s*:\s*<b>\s*([\d,]+)\s*</b>\s*건", html)
        listing = MssResults()
        listing.feed(html)
        if not index or not count or listing.fields != fields:
            raise ValueError("공식 목록에서 검색 범위를 확인할 수 없습니다")
        current, last = (int(part.replace(",", "")) for part in index.groups())
        if current != page or entries.keys() & listing.posts.keys():
            raise ValueError("공식 목록 페이지가 반복됐습니다")
        entries.update(listing.posts)
        if current == last:
            complete = len(entries) == int(count[1].replace(",", ""))
            break
    else:
        complete = False
    return {
        post_id: title for post_id, title in entries.items()
        if "광명" in title and any(word in title for word in ("행복주택", "임대주택", "지원주택", "공공임대"))
    }, complete


def document_context(filename: str, raw: bytes, origin: str, address: str) -> AttachmentContext:
    content = first_page_text(raw)
    dates = posted_dates(filename, content)
    posted = date.fromisoformat(next(iter(dates))) if len(dates) == 1 else None
    title = next((
        line.strip() for line in content.splitlines()[:12] if "광명" in line and "모집" in line
    ), Path(filename).stem.replace("_", " "))
    return AttachmentContext("gmuc", title, "경기도", "광명시", posted, origin, address)


def collect_gmuc(database: sqlite3.Connection, data_dir: Path, start: date, end: date, max_pages: int) -> int:
    session = PublicWebSession()
    print(f"\n조회 중  광명도시공사 / 경기지방중소벤처기업청 재게시  {start} ~ {end}", flush=True)
    try:
        posts, complete = find_posts(session, start, end, max_pages)
    except (ValueError, OSError) as error:
        print(f"  광명 재게시 조회 실패 | {error}")
        return 2

    added = reused = waiting = 0
    for post_id, title in posts.items():
        origin = f"{MSS}{BOARD}View.do?{urlencode({'bcIdx': post_id, 'cbIdx': BOARD_ID})}"
        try:
            attachments = MssAttachments(post_id)
            attachments.feed(read_html(session, origin))
        except (ValueError, OSError) as error:
            print(f"  확인 대기 | {title} | {error}")
            waiting += 1
            continue
        if not attachments.links:
            print(f"  확인 대기 | {title} | 공개 목록에 광명도시공사 모집공고 PDF가 표시되지 않습니다")
            waiting += 1
        for address, filename in attachments.links.items():
            try:
                raw, _ = session.fetch(address, MAX_PDF_BYTES)
                context = document_context(filename, raw, origin, address)
                result = archive_pdf(database, data_dir, context, filename, raw, reuse_registered=True)
            except (ValueError, OSError, sqlite3.Error, RuntimeError) as error:
                print(f"  확인 대기 | {filename} | {error}")
                waiting += 1
                continue
            added += int(result["new_attachment"])
            reused += int(not result["new_attachment"])
            print(f"  {'보관 완료' if result['new_attachment'] else '기존 보관본 재사용'} | {result['title']}")
            print(f"    검토 요약 {result['summary']}")
    if not complete:
        print("  광명 재게시 목록 일부만 확인했습니다")
    status = "부분 수집" if waiting or not complete else ("정상 0건" if not posts else "정상")
    print(f"광명 재게시 | {status} | 보관 {added}건 · 기존 {reused}건 · 확인 대기 {waiting}건")
    return 2 if waiting or not complete else 0
