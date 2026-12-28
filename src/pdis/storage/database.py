import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from pdis.housing.sources import hug
from pdis.housing.sources.public_api import SOURCES

KST = timezone(timedelta(hours=9), "KST")
MIGRATIONS = ("schema.sql", "migration_2.sql", "migration_3.sql", "migration_4.sql", "migration_5.sql")
SCHEMA_VERSION = len(MIGRATIONS)
RUN_QUERY = """
    SELECT r.id, r.source_code, s.provider, s.dataset_url, r.mode, r.parent_run_id,
           r.started_at, r.finished_at, r.status, r.raw_sha256, a.relative_path,
           a.size_bytes, r.snapshot_id, h.encoding, h.parser_version, r.error, r.query_json,
           r.new_count, r.changed_count, r.unchanged_count, r.duplicate_count,
           CASE WHEN h.id IS NOT NULL THEN (
               SELECT count(*) FROM hug_snapshot_row WHERE snapshot_id = h.id
           ) END AS accepted_rows,
           CASE WHEN h.id IS NOT NULL THEN (
               SELECT count(*) FROM hug_snapshot_issue WHERE snapshot_id = h.id
           ) END AS rejected_rows,
           (
               SELECT reason FROM hug_snapshot_issue WHERE snapshot_id = h.id
               ORDER BY record_number LIMIT 1
           ) AS first_rejection
    FROM collection_run AS r
    JOIN source AS s ON s.code = r.source_code
    LEFT JOIN raw_artifact AS a ON a.sha256 = r.raw_sha256
    LEFT JOIN hug_snapshot AS h ON h.id = r.snapshot_id
"""


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def open_database(data_dir: Path) -> sqlite3.Connection:
    data_dir.mkdir(parents=True, exist_ok=True)
    database = sqlite3.connect(data_dir / "pdis.sqlite3", timeout=15)
    database.row_factory = sqlite3.Row
    try:
        database.execute("PRAGMA foreign_keys = ON")
        version = database.execute("PRAGMA user_version").fetchone()[0]
        if version < SCHEMA_VERSION:
            with database:
                database.execute("BEGIN IMMEDIATE")
                version = database.execute("PRAGMA user_version").fetchone()[0]
                for filename in MIGRATIONS[version:]:
                    schema = Path(__file__).with_name(filename).read_text(encoding="utf-8")
                    statement = ""
                    for line in schema.splitlines(keepends=True):
                        statement += line
                        if sqlite3.complete_statement(statement):
                            database.execute(statement)
                            statement = ""
                version = database.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            raise sqlite3.DatabaseError(f"unsupported PDIS schema version {version}")
    except (sqlite3.Error, OSError):
        database.close()
        raise
    return database


def start_run(
    database: sqlite3.Connection,
    parent_run_id: int | None = None,
    *,
    source_code: str = hug.CODE,
    query_json: str | None = None,
    source_details: tuple[str, str] | None = None,
) -> int:
    if source_details is not None:
        provider, document = source_details
    elif source_code == hug.CODE:
        provider, document = hug.PROVIDER, hug.DATASET_URL
    else:
        source = SOURCES[source_code]
        provider, document = source.provider, source.document
    mode = "replay" if parent_run_id is not None else ("import" if query_json is None else "collect")
    with database:
        database.execute(
            "INSERT INTO source VALUES (?, ?, ?) ON CONFLICT(code) DO NOTHING",
            (source_code, provider, document),
        )
        cursor = database.execute(
            """
            INSERT INTO collection_run (source_code, mode, parent_run_id, started_at, status, query_json)
            VALUES (?, ?, ?, ?, 'running', ?)
            """,
            (source_code, mode, parent_run_id, utc_timestamp(), query_json),
        )
    return cursor.lastrowid


def register_raw(database: sqlite3.Connection, digest: str, path: str, size: int) -> None:
    database.execute(
        """
        INSERT INTO raw_artifact (sha256, relative_path, size_bytes)
        VALUES (?, ?, ?) ON CONFLICT (sha256) DO NOTHING
        """,
        (digest, path, size),
    )


def attach_raw(database: sqlite3.Connection, run_id: int, digest: str, path: str, size: int) -> None:
    with database:
        register_raw(database, digest, path, size)
        database.execute("UPDATE collection_run SET raw_sha256 = ? WHERE id = ?", (digest, run_id))


def finish_run(
    database: sqlite3.Connection,
    run_id: int,
    status: str,
    *,
    snapshot_id: int | None = None,
    error: str | None = None,
) -> None:
    database.execute(
        """
        UPDATE collection_run SET status = ?, finished_at = ?, snapshot_id = ?, error = ?
        WHERE id = ? AND status = 'running'
        """,
        (status, utc_timestamp(), snapshot_id, error, run_id),
    )


def save_hug_snapshot(
    database: sqlite3.Connection, run_id: int, digest: str, snapshot: hug.HugSnapshot
) -> None:
    with database:
        inserted = database.execute(
            """
            INSERT INTO hug_snapshot (raw_sha256, parser_version, encoding) VALUES (?, ?, ?)
            ON CONFLICT (raw_sha256, parser_version) DO NOTHING
            """,
            (digest, hug.PARSER_VERSION, snapshot.encoding),
        )
        if inserted.rowcount:
            snapshot_id = inserted.lastrowid
            database.executemany(
                """
                INSERT INTO hug_snapshot_row (
                    snapshot_id, record_number, announced_date, announced_time,
                    application_start_date, application_start_time, application_end_date,
                    application_end_time, expected_winner_date, documents_candidate_date,
                    region_name, district_name, exclusive_area_sqm, deposit_krw,
                    dwelling_type, contract_start_date, contract_end_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ((snapshot_id, number, *values) for number, values in snapshot.rows),
            )
            database.executemany(
                "INSERT INTO hug_snapshot_issue (snapshot_id, record_number, reason) VALUES (?, ?, ?)",
                ((snapshot_id, number, reason) for number, reason in snapshot.issues),
            )
        else:
            snapshot_id = database.execute(
                "SELECT id FROM hug_snapshot WHERE raw_sha256 = ? AND parser_version = ?",
                (digest, hug.PARSER_VERSION),
            ).fetchone()[0]
        finish_run(database, run_id, snapshot.status, snapshot_id=snapshot_id)


def get_run(database: sqlite3.Connection, run_id: int) -> dict | None:
    row = database.execute(RUN_QUERY + " WHERE r.id = ?", (run_id,)).fetchone()
    return dict(row) if row is not None else None


def report(database: sqlite3.Connection, day: date) -> dict:
    start = datetime.combine(day, time.min, tzinfo=KST).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    bounds = (start.isoformat(timespec="microseconds"), end.isoformat(timespec="microseconds"))
    runs = database.execute(
        RUN_QUERY + " WHERE r.started_at >= ? AND r.started_at < ? ORDER BY r.started_at, r.id", bounds
    )
    daily = [dict(row) for row in runs]
    latest = database.execute(
        RUN_QUERY + """
        WHERE r.source_code = ? AND r.mode = 'import' AND r.status IN ('success', 'empty')
          AND r.finished_at < ?
        ORDER BY r.finished_at DESC, r.id DESC LIMIT 1
        """,
        (hug.CODE, bounds[1]),
    ).fetchone()
    imports = [run for run in daily if run["mode"] == "import"]
    attempts = [run for run in daily if run["mode"] == "collect"]
    latest_api = database.execute(
        """
        SELECT id, source_code, query_json, finished_at, status FROM (
            SELECT *, row_number() OVER (
                PARTITION BY source_code, query_json ORDER BY finished_at DESC, id DESC
            ) AS position
            FROM collection_run
            WHERE mode = 'collect' AND status IN ('success', 'empty') AND finished_at < ?
        ) WHERE position = 1 ORDER BY source_code, id
        """,
        (bounds[1],),
    )
    return {
        "date": day.isoformat(),
        "timezone": KST.tzname(None),
        "import_completion": {
            "successful": sum(run["status"] in ("success", "empty") for run in imports),
            "attempted": len(imports),
        },
        "latest_successful_import": dict(latest) if latest is not None else None,
        "api_completion": {
            "successful": sum(run["status"] in ("success", "empty") for run in attempts),
            "attempted": len(attempts),
        },
        "latest_successful_api_runs": [dict(row) for row in latest_api],
        "runs": daily,
    }
