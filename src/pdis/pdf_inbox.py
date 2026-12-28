import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from pdis.attachment_archive import AttachmentContext, archive_pdf, archived_attachment, archived_context, context_for_notice
from pdis.housing.notice_identity import notice_key
from pdis.housing.pdf_notice import PARSER_VERSION
from pdis.ocr_approval import prompt_ocr_fields, read_approval, save_approval
from pdis.pdf_ocr import print_scan_review, scan_review
from pdis.regions import REGION_CODES
from pdis.storage.raw import read_raw

DATE_PATTERN = r"(?<!\d)(20\d{2})(?:[.\-/년]\s*|\s+)?(\d{1,2})(?:[.\-/월]\s*|\s+)?(\d{1,2})(?!\d)"
POSTED_PATTERN = re.compile(r"(?:입주자\s*)?모집\s*공고일\s*[:：]?\s*(" + DATE_PATTERN + r")")


@dataclass(frozen=True)
class NoticeCandidate:
    source: str
    external_id: str
    fields: dict


def date_values(text: str) -> set[str]:
    values = set()
    for year, month, day in re.findall(DATE_PATTERN, text):
        try:
            values.add(date(int(year), int(month), int(day)).isoformat())
        except ValueError:
            continue
    return values


def title_key(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).strip()
    text = re.sub(r"^(?:붙임|첨부)\s*\d*\s*[._:\-\s]*", "", text)
    text = re.sub(r"\s+\(\d+\)$", "", text)
    text = re.sub(DATE_PATTERN, "", text)
    compact = re.sub(r"[\W_]+", "", text)
    compact = compact.replace("예비입주자모집", "예비자모집")
    return re.sub(r"공고문?$", "", compact)


def notice_catalog(database: sqlite3.Connection) -> dict[str, list[NoticeCandidate]]:
    records = database.execute(
        """
        SELECT n.source_code, n.external_id, v.content_json FROM notice n
        JOIN notice_version v ON n.id = v.notice_id
        WHERE v.version_number = (
            SELECT max(newer.version_number) FROM notice_version newer
            WHERE newer.notice_id = v.notice_id AND newer.unit_id = v.unit_id
        )
        """
    )
    catalog = {}
    for source, external_id, body in records:
        fields = json.loads(body)
        title = title_key(fields.get("title") or "")
        if title:
            catalog.setdefault(title, []).append(NoticeCandidate(source, external_id, fields))
    return catalog


def first_page_text(raw: bytes) -> str:
    try:
        import pymupdf
    except ImportError:
        raise ValueError("PDF 처리에는 PyMuPDF가 필요합니다 (python -m pip install PyMuPDF)") from None
    try:
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            if document.needs_pass:
                raise ValueError("암호가 설정된 PDF입니다")
            return document[0].get_text(sort=True) if len(document) else ""
    except pymupdf.FileDataError:
        raise ValueError("PDF 내부 형식을 읽을 수 없습니다") from None


def posted_dates(filename: str, page_text: str) -> set[str]:
    dates = set()
    for match in POSTED_PATTERN.finditer(page_text):
        dates.update(date_values(match.group(1)))
    return dates or date_values(Path(filename).stem)


def match_notice(
    catalog: dict[str, list[NoticeCandidate]], filename: str, page_text: str,
) -> tuple[NoticeCandidate | None, set[str], str]:
    dates = posted_dates(filename, page_text)
    heading = [
        line.strip() for line in page_text.splitlines() if line.strip()
    ][:8]
    keys = {title_key(Path(filename).stem)}
    for index in range(len(heading)):
        for size in (1, 2, 3):
            keys.add(title_key(" ".join(heading[index:index + size])))

    possible = [candidate for key in keys for candidate in catalog.get(key, ())]
    dated = [candidate for candidate in possible if candidate.fields.get("announced_date") in dates]
    groups = {}
    for candidate in dated:
        key = notice_key(candidate.source, candidate.external_id, candidate.fields)
        groups.setdefault(key, []).append(candidate)
    if len(groups) != 1:
        if not possible:
            reason = "DB에서 일치하는 공고 제목을 찾지 못했습니다"
        elif not dated:
            reason = "게시일이 일치하는 공고를 확인할 수 없습니다"
        else:
            reason = "제목과 게시일이 같은 공고가 여러 건입니다"
        return None, set(), reason

    key, candidates = next(iter(groups.items()))
    match = next((candidate for candidate in candidates if (candidate.source, candidate.external_id) == key), candidates[0])
    cities = {
        name.split()[0] for candidate in candidates
        if (name := (candidate.fields.get("district") or "").strip())
    }
    return match, cities, ""


def title_cities(catalog: dict[str, list[NoticeCandidate]], match: NoticeCandidate, extra: tuple[str, ...]) -> set[str]:
    """시·군·구 named in the title, among those the stored notices of the same 시·도 use."""
    region = REGION_CODES.get(match.fields.get("region"))
    names = {(candidate.fields.get("district") or "").split(" ", 1)[0]
             for candidates in catalog.values() for candidate in candidates
             if region and REGION_CODES.get(candidate.fields.get("region")) == region}
    names.update(extra)
    return {name for name in names if name and name not in REGION_CODES
            and re.search(rf"(?<![가-힣]){re.escape(name)}", match.fields["title"])}


def pending_paths(inbox: Path) -> list[Path]:
    if not inbox.exists():
        return []
    return sorted(
        (file for file in inbox.iterdir() if file.is_file() and file.suffix.lower() == ".pdf"),
        key=lambda path: path.name.casefold(),
    )


def prompt_for_registration(path: Path, page_text: str) -> AttachmentContext | None:
    try:
        if input("    독립 공고문으로 등록할까요? [y/N] ").strip().lower() != "y":
            return None
        print("    공식 공고를 보고 입력하세요. 대괄호 안 값은 Enter로 사용할 수 있습니다.")
        title = input(f"    공고명 [{path.stem}] ").strip() or path.stem
        while True:
            source = input("    기관 코드 (gh, lh, sh, ih 등) [manual] ").strip().lower() or "manual"
            if re.fullmatch(r"[a-z][a-z0-9-]{0,15}", source):
                break
            print("    기관 코드는 영문으로 시작하고 영문·숫자·하이픈으로 입력하세요.")
        region = input("    시·도 [지역 미확인] ").strip() or "지역 미확인"
        city = input("    시·군·구 [시군구 미확인] ").strip() or "시군구 미확인"
        dates = posted_dates(path.name, page_text)
        default_date = next(iter(dates)) if len(dates) == 1 else ""
        while True:
            value = input(f"    게시일 YYYY-MM-DD [{default_date or '미확인'}] ").strip() or default_date
            try:
                posted = date.fromisoformat(value) if value else None
                break
            except ValueError:
                print("    게시일은 YYYY-MM-DD 형식으로 입력하세요.")
        while True:
            url = input("    공식 게시글 URL (선택) ").strip()
            if not url:
                break
            try:
                parsed = urlsplit(url)
                if parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username and not any(
                    char.isspace() for char in url
                ):
                    break
            except ValueError:
                pass
            print("    공식 게시글의 http:// 또는 https:// 주소를 입력하세요.")
        return AttachmentContext(source, title, region, city, posted, url or None)
    except EOFError:
        return None


def review_scan(
    database: sqlite3.Connection, data_dir: Path, path: Path, raw: bytes, digest: str,
    review: tuple[Path, list[dict]], previous: sqlite3.Row | None, interactive: bool,
) -> str:
    existing = read_approval(data_dir, digest)
    fallback = "reused" if existing and previous is not None else "waiting"
    if not interactive and fallback == "reused":
        read_raw(data_dir, digest, relative_path=previous["relative_path"])
        print(f"  기존 OCR 승인 사용 | {path.name}")
        return fallback
    print_scan_review(path, *review, previously_approved=fallback == "reused")
    if not interactive:
        return fallback
    try:
        if input("    원문과 대조한 값을 승인할까요? [y/N] ").strip().lower() != "y":
            return fallback
        fields = prompt_ocr_fields(len(review[1]))
        if not fields:
            return fallback
        if previous is not None:
            context = archived_context(database, previous, Path(previous["archive_folder"]))
        else:
            match, cities, _ = match_notice(notice_catalog(database), path.name, "")
            if match is not None:
                city = next(iter(cities)) if len(cities) == 1 else ("복수 시군구" if cities else "시군구 미확인")
                context = context_for_notice(database, match.source, match.external_id, city)
            else:
                context = prompt_for_registration(path, "")
        if context is None:
            return fallback
        print(f"    연결할 공고 | {context.title} | {context.origin_url or '공식 링크 미확인'}")
        if deadline := fields.get("deadline"):
            print(f"    접수 마감 {deadline['value']} · PDF {deadline['page']}쪽")
        if rent := fields.get("rent"):
            unit = " · ".join(part for part in (rent["complex"], rent["unit_type"]) if part)
            print(f"    임대조건 {unit} · {rent['audience'] or '공급대상 미확인'}")
            for key, label in (("deposit_krw", "보증금"), ("monthly_rent_krw", "월세")):
                if amount := rent.get(key):
                    print(f"      {label} {amount['value']:,}원 · PDF {amount['page']}쪽")
        if input("    입력한 값과 쪽수를 이 공고에 저장할까요? [y/N] ").strip().lower() != "y":
            return fallback
    except EOFError:
        return fallback
    result = archive_pdf(database, data_dir, context, path.name, raw, reuse_registered=True)
    with database:
        database.execute("BEGIN IMMEDIATE")
        save_approval(data_dir, digest, result["folder"], result["origin_url"], fields)
    print(f"  OCR 승인 저장 | {path.name} | 일일 요약 갱신: python run_collection.py --report")
    return "imported" if result["new_attachment"] else "reused"


def process_inbox(
    database: sqlite3.Connection, data_dir: Path, inbox: Path, priority_cities: tuple[str, ...],
    *, interactive: bool = False,
) -> int:
    paths = pending_paths(inbox)
    if not paths:
        print("inbox에 가져올 PDF가 없습니다.")
        return 0

    print(f"\ninbox PDF 확인 ({len(paths)}건)")
    counts = {"imported": 0, "reused": 0, "waiting": 0}
    catalog = None
    for path in paths:
        try:
            raw = path.read_bytes()
            digest = sha256(raw).hexdigest()
            previous = archived_attachment(database, digest)
            context = None
            if previous is not None:
                extraction = previous["result_json"]
                if extraction and json.loads(extraction).get("text_pages") == 0:
                    review = scan_review(raw, digest, data_dir)
                    if review is not None:
                        outcome = review_scan(database, data_dir, path, raw, digest, review, previous, interactive)
                        counts[outcome] += 1
                        continue
                folder = previous["archive_folder"]
                output = data_dir / folder / "02_추출"
                suffix = f"{digest[:12]}-v{PARSER_VERSION}"
                if previous["parser_version"] and all((output / name).is_file() for name in (
                    f"검토요약-{suffix}.md", f"추출-{suffix}.json",
                )):
                    read_raw(data_dir, digest, relative_path=previous["relative_path"])
                    print(f"  이미 보관 | {path.name}\n    {data_dir / folder}")
                    counts["reused"] += 1
                    continue
            else:
                if not raw.startswith(b"%PDF-"):
                    raise ValueError("파일 내용이 PDF 형식이 아닙니다")
                page_text = first_page_text(raw)
                if not page_text.strip():
                    review = scan_review(raw, digest, data_dir)
                    if review is not None:
                        outcome = review_scan(database, data_dir, path, raw, digest, review, previous, interactive)
                        counts[outcome] += 1
                        continue
                if catalog is None:
                    catalog = notice_catalog(database)
                match, cities, reason = match_notice(catalog, path.name, page_text)
                if match is None:
                    print(f"  확인 대기 | {path.name} | {reason}")
                    context = prompt_for_registration(path, page_text) if interactive else None
                    if context is None:
                        counts["waiting"] += 1
                        continue
                else:
                    if not cities:
                        cities = title_cities(catalog, match, priority_cities)
                    city = next(iter(cities)) if len(cities) == 1 else ("복수 시군구" if cities else "시군구 미확인")
                    context = context_for_notice(database, match.source, match.external_id, city)
            result = archive_pdf(database, data_dir, context, path.name, raw, reuse_registered=True)
            if result["new_attachment"]:
                counts["imported"] += 1
                status = "보관 완료"
            else:
                counts["reused"] += 1
                status = "기존 보관본 사용"
            print(
                f"  {status} | {path.name} | {result['title']}\n"
                f"    검토 요약 {result['summary']}"
            )
        except (ValueError, OSError, sqlite3.Error, RuntimeError) as error:
            detail = str(error) if isinstance(error, ValueError) else type(error).__name__
            print(f"  확인 대기 | {path.name} | {detail}")
            counts["waiting"] += 1
    print(f"inbox 결과 | 보관 {counts['imported']}건 · 기존 {counts['reused']}건 · 확인 대기 {counts['waiting']}건")
    return 2 if counts["waiting"] else 0
