import json
import sqlite3
from dataclasses import dataclass
from hashlib import sha256

from pdis.housing.sources.public_api import NoticeRecord, ResponseError
from pdis.storage.database import finish_run


@dataclass(frozen=True)
class LocatedNotice:
    record: NoticeRecord
    page: int
    attempt: int
    position: int


def save_notices(
    database: sqlite3.Connection,
    run_id: int,
    source: str,
    notices: list[LocatedNotice],
    duplicates: int,
) -> None:
    new = changed = unchanged = 0
    with database:
        database.execute("BEGIN IMMEDIATE")
        observed_at = database.execute(
            "SELECT started_at FROM collection_run WHERE id = ?", (run_id,)
        ).fetchone()[0]
        for item in notices:
            record = item.record
            notice = database.execute(
                """
                SELECT id, last_seen_at FROM notice WHERE source_code = ? AND external_id = ?
                """,
                (source, record.external_id),
            ).fetchone()
            if notice is None:
                cursor = database.execute(
                    """
                    INSERT INTO notice (source_code, external_id, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (source, record.external_id, observed_at, observed_at),
                )
                notice_id = cursor.lastrowid
            else:
                if notice["last_seen_at"] > observed_at:
                    raise ResponseError("a newer run already published a matching notice")
                notice_id = notice["id"]
                database.execute("UPDATE notice SET last_seen_at = ? WHERE id = ?", (observed_at, notice_id))
            content = json.dumps(record.fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            digest = sha256(content.encode("utf-8")).hexdigest()
            previous = database.execute(
                """
                SELECT id, content_sha256, version_number FROM notice_version
                WHERE notice_id = ? AND unit_id = ? ORDER BY version_number DESC LIMIT 1
                """,
                (notice_id, record.unit_id),
            ).fetchone()
            if previous is not None and previous["content_sha256"] == digest:
                version_id = previous["id"]
                unchanged += 1
            else:
                version_number = 1 if previous is None else previous["version_number"] + 1
                version = database.execute(
                    """
                    INSERT INTO notice_version (notice_id, unit_id, version_number, content_sha256, content_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (notice_id, record.unit_id, version_number, digest, content),
                )
                version_id = version.lastrowid
                new += previous is None
                changed += previous is not None
            database.execute(
                """
                INSERT INTO notice_observation
                    (run_id, notice_version_id, page_number, attempt_number, record_number)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, version_id, item.page, item.attempt, item.position),
            )
        database.execute(
            """
            UPDATE collection_run SET new_count = ?, changed_count = ?, unchanged_count = ?, duplicate_count = ?
            WHERE id = ?
            """,
            (new, changed, unchanged, duplicates, run_id),
        )
        finish_run(database, run_id, "success" if notices else "empty")
