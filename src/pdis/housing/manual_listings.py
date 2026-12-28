import csv
import io
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from pdis.housing.cost_comparison import (
    MarketSample, area_key, compare_transaction, decode_csv, period_covered, row_identity, transaction_date, won,
)
from pdis.housing.listing_conditions import evaluate_conditions
from pdis.storage.database import register_raw
from pdis.storage.raw import read_raw, save_raw

COLUMNS = (
    "listing_id", "district", "complex_name", "lot", "build_year", "exclusive_area_m2",
    "deposit_krw", "monthly_rent_krw", "posted_on", "checked_on", "source_url",
)
MANAGEMENT_LAG_MONTHS = 3
RENT_LOOKBACK_DAYS = 90


def normalize_listing(row: dict[str, str], today: date) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", row["listing_id"]):
        raise ValueError("listing_id는 영문·숫자로 시작하는 고유 ID를 사용하세요")
    district = " ".join(row["district"].split())
    region = re.fullmatch(r"경기도 (부천시|광명시)(?: .+)?", district)
    if not region or not row["complex_name"]:
        raise ValueError("district는 경기도 부천시 또는 경기도 광명시로 시작하고 단지명이 필요합니다")
    build_year = row["build_year"]
    if build_year and not re.fullmatch(r"[0-9]{4}", build_year):
        raise ValueError("build_year는 네 자리 연도를 입력하세요")
    area = area_key(row["exclusive_area_m2"])
    if row["exclusive_area_m2"] and area is None:
        raise ValueError("exclusive_area_m2는 0보다 큰 숫자를 입력하세요")
    amounts = {}
    for label in ("deposit_krw", "monthly_rent_krw"):
        value = row[label]
        if value and not re.fullmatch(r"[0-9]{1,18}|[0-9]{1,3}(?:,[0-9]{3}){1,5}", value):
            raise ValueError(f"{label}는 0 이상의 원 단위 정수를 입력하세요")
        amounts[label] = int(value.replace(",", "")) if value else None
    posted = row["posted_on"]
    checked = row["checked_on"]
    if any(not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) for value in (checked, posted or checked)):
        raise ValueError("확인일과 게시일은 YYYY-MM-DD로 입력하세요")
    try:
        checked_day = date.fromisoformat(checked)
        posted_day = date.fromisoformat(posted) if posted else None
    except ValueError:
        raise ValueError("유효한 확인일과 게시일을 입력하세요") from None
    if checked_day > today:
        raise ValueError("확인일은 오늘 이후일 수 없습니다")
    if posted_day and posted_day > checked_day:
        raise ValueError("게시일은 확인일 이후일 수 없습니다")
    source_url = row["source_url"]
    if source_url:
        try:
            parsed = urlsplit(source_url)
        except ValueError:
            raise ValueError("출처 링크 형식을 확인하세요") from None
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
                or any(character.isspace() or ord(character) < 32 for character in source_url)):
            raise ValueError("출처는 http 또는 https 링크를 입력하세요")
    return {"listing_id": row["listing_id"], "city": region[1], "legal_district": district,
            "complex_name": " ".join(row["complex_name"].split()), "lot": row["lot"] or None,
            "build_year": build_year or None, "exclusive_area_m2": format(area.normalize(), "f") if area else None,
            **amounts, "posted_on": posted or None, "checked_on": checked, "source_url": source_url or None}


def read_listings(raw: bytes, today: date) -> list[tuple[int, dict]]:
    try:
        text = decode_csv(raw)
    except UnicodeDecodeError:
        raise ValueError("수기 매물 CSV의 문자 형식을 읽을 수 없습니다. Excel에서 'CSV UTF-8'로 저장하세요") from None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if reader.fieldnames is None or sorted(reader.fieldnames) != sorted(COLUMNS):
        raise ValueError("수기 매물 CSV 열을 확인하세요. README의 양식을 사용할 수 있습니다")
    rows = []
    seen = {}
    for row in reader:
        number = reader.line_num
        if None not in row and not any((value or "").strip() for value in row.values()):
            continue
        try:
            if None in row or None in row.values():
                raise ValueError("열 개수가 맞지 않습니다")
            listing = normalize_listing({key: value.strip() for key, value in row.items()}, today)
            first, previous = seen.setdefault((listing["listing_id"], listing["checked_on"]), (number, listing))
            if previous != listing:
                raise ValueError(f"{first}행과 listing_id·확인일이 같지만 내용이 다릅니다")
            rows.append((number, listing))
        except ValueError as error:
            raise ValueError(f"수기 매물 CSV {number}행 | {error}") from None
    return rows


def import_listings(database, data_dir: Path, filename: Path, today: date) -> dict:
    raw = filename.read_bytes()
    rows = read_listings(raw, today)
    if not rows:
        return {"status": "empty", "input_count": 0, "added_count": 0, "unchanged_count": 0, "corrected": [],
                "skipped_cancelled": []}
    with database:
        database.execute("BEGIN IMMEDIATE")
        digest = sha256(raw).hexdigest()
        existing = database.execute("SELECT relative_path FROM raw_artifact WHERE sha256 = ?", (digest,)).fetchone()
        if existing:
            read_raw(data_dir, digest, relative_path=existing["relative_path"])
        else:
            _, relative = save_raw(data_dir, raw)
            register_raw(database, digest, relative, len(raw))
        added = 0
        corrected = []
        skipped = []
        for number, row in rows:
            content = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            content_digest = sha256(content.encode("utf-8")).hexdigest()
            latest = database.execute("""
                SELECT content_sha256, cancelled FROM manual_listing_observation
                WHERE listing_id = ? AND checked_on = ? AND (cancelled = 0 OR content_sha256 = ?)
                ORDER BY cancelled DESC, id DESC LIMIT 1
            """, (row["listing_id"], row["checked_on"], content_digest)).fetchone()
            entry = {"listing_id": row["listing_id"], "checked_on": row["checked_on"]}
            if latest and latest["content_sha256"] == content_digest:
                if latest["cancelled"]:
                    skipped.append(entry)
                continue
            if latest:
                corrected.append(entry)
            database.execute("""
                INSERT INTO manual_listing_observation
                    (listing_id, city, checked_on, content_sha256, content_json, raw_sha256, record_number)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (row["listing_id"], row["city"], row["checked_on"], content_digest, content, digest, number))
            added += 1
    return {"status": "ok", "input_count": len(rows), "added_count": added,
            "unchanged_count": len(rows) - added - len(skipped), "corrected": corrected, "skipped_cancelled": skipped}


def cancel_listing(database, listing_id: str, checked_on: str) -> dict:
    """Hide a wrong observation from queries while keeping its record and original."""
    with database:
        cancelled = database.execute("""
            UPDATE manual_listing_observation SET cancelled = 1
            WHERE listing_id = ? AND checked_on = ? AND cancelled = 0
        """, (listing_id, checked_on)).rowcount
    if not cancelled:
        raise ValueError(f"취소할 매물 기록이 없습니다 | {listing_id} | {checked_on}")
    return {"status": "ok", "listing_id": listing_id, "checked_on": checked_on, "cancelled_count": cancelled}


def restore_listing(database, listing_id: str, checked_on: str) -> dict:
    """Undo a cancellation; the last registration of that day becomes the visible one again."""
    with database:
        restored = database.execute("""
            UPDATE manual_listing_observation SET cancelled = 0
            WHERE listing_id = ? AND checked_on = ? AND cancelled = 1
        """, (listing_id, checked_on)).rowcount
        if not restored:
            raise ValueError(f"복원할 매물 기록이 없습니다 | {listing_id} | {checked_on}")
        current = database.execute("""
            SELECT content_json FROM manual_listing_observation
            WHERE listing_id = ? AND checked_on = ? ORDER BY id DESC LIMIT 1
        """, (listing_id, checked_on)).fetchone()
    return {"status": "ok", "listing_id": listing_id, "checked_on": checked_on, "restored_count": restored,
            "current": json.loads(current["content_json"])}


def compare_listing(listing: dict, source: dict, market: MarketSample) -> dict:
    day = date.fromisoformat(listing["checked_on"])
    row = {"단지명": listing["complex_name"], "시군구": listing["legal_district"], "번지": listing["lot"] or "",
           "건축년도": listing["build_year"] or "", "전용면적(㎡)": listing["exclusive_area_m2"] or "",
           "계약년월": day.strftime("%Y%m"), "계약일": str(day.day), "계약구분": "", "층": "", "전월세구분": "",
           "NO": str(source["row_number"])}
    key = row_identity(row)
    area = area_key(row["전용면적(㎡)"])
    comparison = compare_transaction(
        row, source, market.reviewed_complexes, market.sales or [],
        extend_sale_lookback=market.extend_sale_lookback, sale_periods=market.sale_periods.get(key, []),
        amounts_krw=(listing["deposit_krw"], listing["monthly_rent_krw"]),
        management_lag_months=MANAGEMENT_LAG_MONTHS,
    )
    if reference := comparison["management_fee"]["reference"]:
        same_month = reference["month"] == day.strftime("%Y-%m")
        comparison["management_fee"]["month_basis"] = "checked_month" if same_month else "latest_published_month"
        comparison["monthly_cost"]["management_month"] = reference["month"]
    start = day - timedelta(days=RENT_LOOKBACK_DAYS)
    rent_covered = key is not None and period_covered(row["시군구"], start, day, market.rent_periods.get(key, []))
    comparable_rents = []
    for rent, evidence in market.rents:
        if key is None or area is None:
            break
        if (row_identity(rent) != key
                or area_key(rent["전용면적(㎡)"]) != area):
            continue
        contract = transaction_date(rent)
        deposit, rent_amount = won(rent["보증금(만원)"]), won(rent["월세금(만원)"])
        if deposit is not None and rent_amount is not None and start <= contract <= day:
            comparable_rents.append({"contract_date": contract.isoformat(), "lease_type": rent["전월세구분"],
                                     "deposit_krw": deposit, "monthly_rent_krw": rent_amount,
                                     "evidence": {**evidence, "row_number": int(rent["NO"])}})
    return {**{name: comparison[name] for name in ("management_fee", "monthly_cost", "sale_reference")},
            "rent_reference": {"state": ("reference" if comparable_rents else "no_transactions" if rent_covered and area
                                         else "unconfirmed"),
                               "period": {"start": start.isoformat(), "end": day.isoformat(), "fully_searched": rent_covered},
                               "transactions": sorted(comparable_rents, key=lambda item: item["contract_date"], reverse=True)}}


def list_listings(database, data_dir: Path, city: str, market: MarketSample | None) -> dict:
    records = database.execute("""
        SELECT o.content_json, o.raw_sha256, o.record_number, raw.relative_path
        FROM manual_listing_observation AS o
        JOIN raw_artifact AS raw ON raw.sha256 = o.raw_sha256
        WHERE (? = '' OR o.city = ?) AND o.id = (
            SELECT latest.id FROM manual_listing_observation AS latest
            WHERE latest.listing_id = o.listing_id AND latest.cancelled = 0
            ORDER BY latest.checked_on DESC, latest.id DESC LIMIT 1
        )
        ORDER BY o.checked_on DESC, o.listing_id
    """, (city, city))
    rows = []
    verified = set()
    for record in records:
        listing = json.loads(record["content_json"])
        digest = record["raw_sha256"]
        if digest not in verified:
            read_raw(data_dir, digest, relative_path=record["relative_path"])
            verified.add(digest)
        source = {"source_url": listing["source_url"], "file": record["relative_path"],
                  "sha256": digest, "row_number": record["record_number"]}
        comparison = compare_listing(listing, source, market) if market else {
            "management_fee": {"state": "unconfirmed", "reference": None, "actual_household_krw": None},
            "monthly_cost": {"state": "unconfirmed", "rent_plus_management_krw": None},
            "rent_reference": {"state": "unconfirmed", "transactions": []},
            "sale_reference": {"state": "unconfirmed", "deposit_to_price_percent": None, "sales": []},
        }
        rows.append({**listing, "source_evidence": source, **comparison,
                     "conditions": evaluate_conditions(listing, comparison["sale_reference"])})
    return {"schema_version": 1, "count": len(rows), "market_sample": market.review if market else None, "listings": rows}
