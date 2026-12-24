import json
import sqlite3
from dataclasses import asdict
from http.client import HTTPException
from pathlib import Path
from time import sleep

from pdis.api_config import api_connection
from pdis.housing.sources import hug
from pdis.housing.sources.public_api import ApiPage, ApiSource, Query, ResponseError, include_notice, notice_record, parse_page
from pdis.http_api import HttpResponse, request_page, retry_delay
from pdis.storage.database import attach_raw, finish_run, get_run, register_raw, save_hug_snapshot, start_run, utc_timestamp
from pdis.storage.notices import LocatedNotice, save_notices
from pdis.storage.raw import read_raw, save_raw


def save_attempt(
    database: sqlite3.Connection,
    data_dir: Path,
    run_id: int,
    page: int,
    attempt: int,
    response: HttpResponse | None,
    parsed: ApiPage | None,
    error: str | None,
) -> None:
    artifact = save_raw(data_dir, response.body) if response is not None else None
    with database:
        if artifact is not None:
            register_raw(database, *artifact, len(response.body))
        database.execute(
            """
            INSERT INTO api_fetch_attempt (
                run_id, page_number, attempt_number, attempted_at, http_status, result_code, error, raw_sha256
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id, page, attempt, utc_timestamp(), response.status if response is not None else None,
                parsed.result_code if parsed is not None else None, error, artifact[0] if artifact else None,
            ),
        )


def fetch_page(
    database: sqlite3.Connection, data_dir: Path, run_id: int, source: ApiSource, query: Query,
    page: int, key: str,
) -> tuple[ApiPage, int]:
    parameters = query.parameters(source.code, page)
    for attempt in range(1, 4):
        response = parsed = None
        retry = False
        try:
            response = request_page(source, parameters, key)
            if response.status == 200:
                parsed = parse_page(source.code, response.body, page, query.page_size, request_params=parameters)
                error = None
            else:
                retry = response.status == 429 or response.status in (500, 502, 503, 504)
                error = f"HTTP {response.status}"
        except (OSError, HTTPException) as failure:
            error = type(failure).__name__
            retry = True
        except ResponseError as failure:
            error = str(failure)
        save_attempt(database, data_dir, run_id, page, attempt, response, parsed, error)
        if parsed is not None:
            return parsed, attempt
        if not retry or attempt == 3:
            raise ResponseError(error)
        delay = retry_delay(response.retry_after if response is not None else None, attempt)
        if delay > 30:
            raise ResponseError(f"{error}; retry deferred by provider")
        sleep(delay)
    raise AssertionError("unreachable fetch state")


def run_api(
    database: sqlite3.Connection, data_dir: Path, source: ApiSource, query: Query,
    *, api_config: Path | None = None,
) -> dict:
    source, key = api_connection(source, api_config)
    query_fields = asdict(query)
    if not query.regions:
        query_fields.pop("regions")
    if source.code in {"hug_api", "sh_api"}:
        query_fields["endpoint"] = source.endpoint
    query_json = json.dumps(query_fields, default=str, sort_keys=True)
    run_id = start_run(database, source_code=source.code, query_json=query_json)
    total = None
    accepted = {}
    observed_pages = set()
    duplicates = 0
    snapshot_rows = []
    try:
        for page_number in range(1, query.max_pages + 1):
            page, attempt = fetch_page(database, data_dir, run_id, source, query, page_number, key)
            if total is not None and page.total != total:
                raise ResponseError("provider total changed between pages")
            total = page.total
            if source.code == "hug_api":
                snapshot_rows.extend(page.records)
                if page_number * query.page_size >= total:
                    snapshot = hug.parse_api_rows(snapshot_rows)
                    raw = json.dumps(snapshot_rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    digest, path = save_raw(data_dir, raw)
                    attach_raw(database, run_id, digest, path, len(raw))
                    save_hug_snapshot(database, run_id, digest, snapshot)
                    break
                continue
            located = []
            for position, row in enumerate(page.records, start=1):
                try:
                    record = notice_record(source.code, row)
                except ResponseError as error:
                    raise ResponseError(f"page {page_number}, record {position}: {error}") from None
                located.append(LocatedNotice(record, page_number, attempt, position))
            identities = frozenset((item.record.external_id, item.record.unit_id) for item in located)
            if identities and identities in observed_pages:
                raise ResponseError("provider repeated the same page identities")
            observed_pages.add(identities)
            for item in located:
                if not include_notice(source.code, item.record, query):
                    continue
                identity = (item.record.external_id, item.record.unit_id)
                previous = accepted.get(identity)
                if previous is None:
                    accepted[identity] = item
                elif previous.record == item.record:
                    duplicates += 1
                else:
                    raise ResponseError("conflicting records share a source ID in this query")
            if page_number * query.page_size >= total:
                save_notices(database, run_id, source.code, list(accepted.values()), duplicates)
                break
        else:
            raise ResponseError("page budget reached before the provider total")
    except KeyboardInterrupt:
        with database:
            finish_run(database, run_id, "interrupted", error="stopped by keyboard interrupt")
        raise
    except (OSError, ResponseError, sqlite3.Error) as error:
        reason = str(error) if isinstance(error, ResponseError) else type(error).__name__
        with database:
            finish_run(database, run_id, "partial" if accepted or snapshot_rows else "failed", error=reason)
    return get_run(database, run_id)


def replay_api(database: sqlite3.Connection, data_dir: Path, original: dict) -> dict:
    """Verify and parse each archived response without altering published notice versions."""
    source = original["source_code"]
    query = json.loads(original["query_json"])
    responses = database.execute(
        """
        SELECT page_number, result_code, raw_sha256 FROM api_fetch_attempt
        WHERE run_id = ? AND raw_sha256 IS NOT NULL ORDER BY page_number, attempt_number
        """,
        (original["id"],),
    ).fetchall()
    if not responses:
        raise ValueError("the requested API run has no archived responses")
    checked = 0
    parsed = 0
    normalized = 0
    for response in responses:
        raw = read_raw(data_dir, response["raw_sha256"])
        checked += 1
        if response["result_code"] is not None:
            page = parse_page(source, raw, response["page_number"], query["page_size"])
            if page.result_code != response["result_code"]:
                raise ValueError("archived API result code does not match")
            parsed += 1
            if source == "hug_api":
                normalized += len(hug.parse_api_rows(page.records).rows)
            else:
                for record in page.records:
                    notice_record(source, record)
                    normalized += 1
    return {
        "run_id": original["id"], "source": source, "verified_responses": checked,
        "parsed_pages": parsed, "normalized_records": normalized,
    }
