import json
import os
import re
import sqlite3
from dataclasses import dataclass, replace
from datetime import date
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote

from pdis.housing.pdf_notice import PARSER_VERSION, parse_pdf
from pdis.storage.database import register_raw, utc_timestamp
from pdis.storage.raw import read_raw, save_raw


@dataclass(frozen=True)
class AttachmentContext:
    source: str
    title: str
    region: str
    city: str
    posted: date | None
    origin_url: str | None
    file_url: str | None = None
    notice_id: int | None = None
    external_id: str | None = None


def context_for_notice(database: sqlite3.Connection, source: str, external_id: str, city: str) -> AttachmentContext:
    row = database.execute(
        """
        SELECT n.id, v.content_json FROM notice AS n
        JOIN notice_version AS v ON v.notice_id = n.id
        WHERE n.source_code = ? AND n.external_id = ?
        ORDER BY v.id DESC LIMIT 1
        """,
        (source, external_id),
    ).fetchone()
    if row is None:
        raise ValueError("해당 공고 ID를 로컬 DB에서 찾을 수 없습니다")
    source_fields = json.loads(row["content_json"])
    posted = source_fields.get("announced_date")
    return AttachmentContext(
        source, source_fields["title"], source_fields.get("region") or "지역 미확인", city,
        date.fromisoformat(posted) if posted else None, source_fields.get("url"),
        notice_id=row["id"], external_id=external_id,
    )


def folder_name(value: str, limit: int = 64) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")[:limit].rstrip(" .")
    if not name or name.split(".")[0].upper() in {
        "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10)),
    }:
        return f"_{name}" if name else "미확인"
    return name


def archive_folder(context: AttachmentContext) -> Path:
    posted = context.posted
    title = context.title
    if posted:
        title = re.sub(rf"^{posted:%Y%m%d}[_\s]+", "", title)
    key = f" [{folder_name(context.external_id, 28)}]" if context.external_id else ""
    label = f"{posted or '게시일미확인'}_{context.source.upper()}_{folder_name(title)}{key}"
    return (
        Path("공고문") / folder_name(context.region, 24) / folder_name(context.city, 24)
        / (f"{posted:%Y}" if posted else "연도 미확인")
        / (f"{posted:%m}" if posted else "월 미확인") / label
    )


def archived_attachment(database: sqlite3.Connection, digest: str) -> sqlite3.Row | None:
    return database.execute(
        """
        SELECT a.archive_folder, a.context_json, a.origin_url, a.file_url,
               n.source_code, n.external_id, r.relative_path, p.parser_version, p.result_json
        FROM notice_attachment a
        JOIN raw_artifact r ON r.sha256 = a.raw_sha256
        LEFT JOIN notice n ON n.id = a.notice_id
        LEFT JOIN pdf_extraction p ON p.raw_sha256 = a.raw_sha256 AND p.parser_version = ?
        WHERE a.raw_sha256 = ?
        ORDER BY a.notice_id IS NULL, a.id LIMIT 1
        """,
        (PARSER_VERSION, digest),
    ).fetchone()


def archived_context(database: sqlite3.Connection, attachment: sqlite3.Row, folder: Path) -> AttachmentContext:
    if attachment["external_id"] is not None:
        context = context_for_notice(database, attachment["source_code"], attachment["external_id"], folder.parts[2])
    else:
        if attachment["context_json"]:
            fields = json.loads(attachment["context_json"])
        else:
            # Older standalone attachments can be recovered from their archive folder.
            posted, source, title = folder.name.split("_", 2)
            fields = {
                "source": source.lower(), "title": title, "region": folder.parts[1], "city": folder.parts[2],
                "posted": None if posted == "게시일미확인" else posted,
            }
        posted = fields.pop("posted")
        context = AttachmentContext(**fields, posted=date.fromisoformat(posted) if posted else None, origin_url=None)
    return replace(context, origin_url=attachment["origin_url"], file_url=attachment["file_url"])


def display_context(row: dict) -> str:
    values = (row[key] for key in ("complex", "unit_type", "application_type", "audience"))
    return " · ".join(value.replace("|", r"\|") for value in values if value)


def write_exports(
    data_dir: Path, folder: Path, original: str, digest: str, context: AttachmentContext, result: dict,
) -> tuple[Path, Path]:
    output = data_dir / folder / "02_추출"
    output.mkdir(parents=True, exist_ok=True)
    suffix = f"{digest[:12]}-v{PARSER_VERSION}"
    metadata = {
        "title": context.title, "source": context.source, "notice_id": context.external_id,
        "origin_url": context.origin_url, "file_url": context.file_url, "original_path": original,
        "sha256": digest, "parser_version": PARSER_VERSION,
    }
    extracted = output / f"추출-{suffix}.json"
    extracted.write_text(json.dumps({**metadata, **result}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = output / f"검토요약-{suffix}.md"
    pdf_link = quote(Path(os.path.relpath(data_dir / original, output)).as_posix())
    lines = [
        f"# {context.title}", "", f"[원본 PDF]({pdf_link})", "",
        f"전체 {result['page_count']}쪽 중 텍스트 {result['text_pages']}쪽. 표에서 인식한 항목은 원문 대조용입니다.",
    ]
    if context.origin_url:
        lines.extend(["", f"[공식 게시글]({context.origin_url})"])
    if result["application_windows"]:
        lines.extend(["", "## 신청 접수 기간", "", "| 시작 | 종료 | 원본 |", "|---|---|---|"])
        lines.extend(f"| {row['start']} | {row['end']} | {row['page']}쪽 |" for row in result["application_windows"])
    if result["areas"]:
        lines.extend(["", "## 주거전용면적", "", "| 주택형·공급대상 | 면적(㎡) | 원본 |", "|---|---:|---|"])
        lines.extend(f"| {display_context(row)} | {row['area_sqm']} | {row['page']}쪽 |" for row in result["areas"])
    if result["rent_terms"]:
        lines.extend([
            "", "## 기본 임대조건", "",
            "| 주택형·공급대상 | 보증금(원) | 월임대료(원) | 원본 |", "|---|---:|---:|---|",
        ])
        lines.extend(
            f"| {display_context(row)} | {row['deposit_krw']:,} | {row['monthly_rent_krw']:,} | {row['page']}쪽 |"
            for row in result["rent_terms"]
        )
    missing = [label for key, label in (
        ("application_windows", "신청 접수 기간"), ("areas", "주거전용면적"), ("rent_terms", "기본 임대조건")
    ) if not result[key]]
    if missing:
        lines.extend(["", f"원문에서 직접 확인할 항목 — {', '.join(missing)}."])
    summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary, extracted


def archive_pdf(
    database: sqlite3.Connection,
    data_dir: Path,
    context: AttachmentContext | None,
    filename: str,
    content: bytes,
    *,
    reuse_registered: bool = False,
) -> dict:
    if not content.startswith(b"%PDF-"):
        raise ValueError("파일 내용이 PDF 형식이 아닙니다")
    digest = sha256(content).hexdigest()
    with database:
        database.execute("BEGIN IMMEDIATE")
        registered = archived_attachment(database, digest) if reuse_registered else None
        if registered is not None:
            folder = Path(registered["archive_folder"])
            saved = archived_context(database, registered, folder)
            if context is not None:
                saved = replace(
                    saved, origin_url=saved.origin_url or context.origin_url, file_url=saved.file_url or context.file_url,
                )
            context = saved
        elif context is not None:
            previous = database.execute(
                "SELECT archive_folder FROM notice_attachment WHERE notice_id = ? ORDER BY id LIMIT 1",
                (context.notice_id,),
            ).fetchone()
            folder = Path(previous[0]) if previous is not None else archive_folder(context)
        else:
            raise ValueError("보관할 공고 정보를 찾을 수 없습니다")
        raw = database.execute("SELECT relative_path FROM raw_artifact WHERE sha256 = ?", (digest,)).fetchone()
        if raw is None:
            name = f"{folder_name(Path(filename).stem, 48)} [{digest[:12]}].pdf"
            _, original = save_raw(data_dir, content, relative_path=folder / "01_원본" / name)
            register_raw(database, digest, original, len(content))
        else:
            original = raw[0]
            read_raw(data_dir, digest, relative_path=original)
        context_json = None
        if context.notice_id is None:
            context_json = json.dumps({
                "source": context.source, "title": context.title, "region": context.region, "city": context.city,
                "posted": context.posted.isoformat() if context.posted else None,
            }, ensure_ascii=False)
        inserted = database.execute(
            """
            INSERT INTO notice_attachment
                (notice_id, archive_folder, filename, origin_url, file_url, raw_sha256, imported_at, context_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (archive_folder, raw_sha256) DO NOTHING
            """,
            (context.notice_id, folder.as_posix(), filename, context.origin_url, context.file_url, digest,
             utc_timestamp(), context_json),
        )
        if inserted.rowcount == 0 and (context.origin_url or context.file_url):
            database.execute(
                """
                UPDATE notice_attachment
                SET origin_url = coalesce(origin_url, ?), file_url = coalesce(file_url, ?)
                WHERE archive_folder = ? AND raw_sha256 = ?
                """,
                (context.origin_url, context.file_url, folder.as_posix(), digest),
            )
        provenance = database.execute(
            "SELECT origin_url, file_url FROM notice_attachment WHERE archive_folder = ? AND raw_sha256 = ?",
            (folder.as_posix(), digest),
        ).fetchone()
        context = replace(context, origin_url=provenance[0], file_url=provenance[1])
    cached = database.execute(
        "SELECT result_json FROM pdf_extraction WHERE raw_sha256 = ? AND parser_version = ?", (digest, PARSER_VERSION)
    ).fetchone()
    if cached is None:
        result = parse_pdf(read_raw(data_dir, digest, relative_path=original))
        with database:
            database.execute(
                """
                INSERT INTO pdf_extraction (raw_sha256, parser_version, parsed_at, result_json)
                VALUES (?, ?, ?, ?) ON CONFLICT (raw_sha256, parser_version) DO NOTHING
                """,
                (digest, PARSER_VERSION, utc_timestamp(), json.dumps(result, ensure_ascii=False)),
            )
    else:
        result = json.loads(cached[0])
    summary, extracted = write_exports(data_dir, folder, original, digest, context, result)
    return {
        "title": context.title, "folder": data_dir / folder, "original": data_dir / original,
        "origin_url": context.origin_url,
        "summary": summary, "json": extracted,
        "reused": raw is not None, "new_attachment": inserted.rowcount == 1,
        "pages": result["page_count"], "areas": len(result["areas"]),
        "rent_terms": len(result["rent_terms"]), "application_windows": len(result["application_windows"]),
    }
