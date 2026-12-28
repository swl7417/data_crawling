import csv
import io
import json
import re
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from pdis.daily_summary import write_report_file
from pdis.storage.database import register_raw
from pdis.storage.raw import read_raw

RENT_URL = "https://rt.molit.go.kr/pt/xls/xls.do?mobileAt=v"
KAPT_URL = "https://www.k-apt.go.kr/apiinfo/goApiInfoSearch.do"
TRANSACTION_COLUMNS = {"NO", "시군구", "번지", "단지명", "전용면적(㎡)", "계약년월", "계약일", "층", "건축년도"}
RENT_COLUMNS = TRANSACTION_COLUMNS | {"전월세구분", "보증금(만원)", "월세금(만원)", "계약구분", "주택유형"}
SALE_COLUMNS = TRANSACTION_COLUMNS | {"거래금액(만원)", "해제사유발생일", "거래유형", "매수자", "매도자", "동"}
FEE_ROWS = {"common_krw": "공용관리비", "usage_krw": "개별사용료", "long_term_reserve_krw": "장기수선충당금 월부과액"}


def decode_csv(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp949")


def transaction_csv(content: bytes, required: set[str]):
    stream = io.StringIO(decode_csv(content), newline="")
    for header in csv.reader(stream):
        if required.issubset(header) and len(set(header)) == len(header):
            break
    else:
        raise ValueError("국토부 아파트 거래 CSV 열을 확인할 수 없습니다")
    for row in csv.DictReader(stream, fieldnames=header):
        if not row.get("NO", "").isdigit() or None in row or None in row.values():
            raise ValueError("국토부 아파트 CSV 거래 행을 확인할 수 없습니다")
        yield row


def sale_coverage(content: bytes) -> tuple[tuple[str, ...], date, date] | None:
    """Return the district and contract dates that an unrestricted sale export was searched for."""
    conditions = {}
    for row in csv.reader(io.StringIO(decode_csv(content), newline="")):
        if SALE_COLUMNS.issubset(row):
            break
        name, separator, value = "".join(row).partition(" : ")
        if separator:
            conditions[name.strip()] = value.strip()
    period = re.fullmatch(r"(\d{4}-\d{2}-\d{2}) ~ (\d{4}-\d{2}-\d{2})", conditions.get("계약일자", ""))
    region = [conditions.get(name, "") for name in ("시도", "시군구", "읍면동")]
    if (not period or not all(region) or conditions.get("실거래구분") != "아파트(매매)"
            or conditions.get("면적") != "전체" or conditions.get("금액선택") != "전체"):
        return None
    district = tuple(" ".join(part for part in region if part != "전체").split())
    return district, date.fromisoformat(period[1]), date.fromisoformat(period[2])


def period_covered(district: str, start: date, end: date, coverage: list[tuple]) -> bool:
    parts = tuple(district.split())
    needed = start
    for searched, first, last in sorted(coverage, key=lambda entry: entry[1]):
        if parts[:len(searched)] == searched and first <= needed <= last:
            needed = last + timedelta(days=1)
    return needed > end


def check_reviewed_fees(entry: dict, content: bytes) -> None:
    """K-apt screens show the published won per square metre times the exclusive area."""
    label = f"{entry['kapt_name']} {entry['management_month']}"
    rates = {}
    for row in csv.reader(io.StringIO(decode_csv(content), newline=""), delimiter="\t"):
        if row and row[0].strip() in FEE_ROWS.values():
            if row[0].strip() in rates or len(row) < 3 or not re.fullmatch(r"[0-9]+", row[2].strip()):
                raise ValueError(f"K-apt CSV의 ㎡당 관리비를 확인할 수 없습니다 | {label}")
            rates[row[0].strip()] = int(row[2])
    if set(rates) != set(FEE_ROWS.values()):
        raise ValueError(f"K-apt CSV의 ㎡당 관리비를 확인할 수 없습니다 | {label}")
    for fee in entry["amounts"]:
        area = area_key(fee["area_m2"])
        amounts = [fee[key] for key in FEE_ROWS]
        if (area is None or any(type(amount) is not int for amount in amounts)
                or any(abs(rates[name] * area - fee[key]) >= 1 for key, name in FEE_ROWS.items())
                or sum(amounts) != fee["published_total_krw"]):
            raise ValueError(f"검토한 관리비가 K-apt CSV와 다릅니다 | {label} | {fee['area_m2']}㎡")


def rent_csv(content: bytes):
    return transaction_csv(content, RENT_COLUMNS)


def area_key(value: str) -> Decimal | None:
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) and Decimal(value) > 0:
        return Decimal(value)
    return None


def won(value: str) -> int | None:
    if re.fullmatch(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", value):
        return int(value.replace(",", "")) * 10_000
    return None


def identity(name: str, district: str, lot: str, year: str) -> tuple[str, str, str, str] | None:
    if all(part.strip() for part in (name, district, lot)) and re.fullmatch(r"[0-9]{4}", year):
        return ("".join(name.split()), " ".join(district.split()), lot.strip(), year)
    return None


def transaction_date(row: dict) -> date:
    return date.fromisoformat(f"{row['계약년월'][:4]}-{row['계약년월'][4:]}-{row['계약일'].zfill(2)}")


def months_before(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def sale_reference(
    row: dict, day: date, deposit: int | None, sales: list[tuple[dict, dict]], *, extend_lookback: bool = False,
    coverage: list[tuple] = (),
) -> dict:
    start = months_before(day, 6)
    covered = period_covered(row["시군구"], start, day, coverage)
    earliest = months_before(day, 12)
    extend_lookback = extend_lookback and period_covered(row["시군구"], earliest, day, coverage)
    if not extend_lookback:
        earliest = start
    complex_key = identity(row["단지명"], row["시군구"], row["번지"], row["건축년도"])
    area = area_key(row["전용면적(㎡)"])
    comparable = {}
    for sale, source in sales:
        if complex_key is None or area is None:
            break
        if (identity(sale["단지명"], sale["시군구"], sale["번지"], sale["건축년도"]) != complex_key
                or area_key(sale["전용면적(㎡)"]) != area
                or sale["해제사유발생일"] not in ("", "-")
                or sale["거래유형"] != "중개거래" or (sale["매수자"], sale["매도자"]) != ("개인", "개인")):
            continue
        sold_on = transaction_date(sale)
        price = won(sale["거래금액(만원)"])
        if not earliest <= sold_on <= day or not price:
            continue
        key = (sold_on.isoformat(), sale["층"], sale["동"], price)
        comparable.setdefault(key, {"contract_date": key[0], "floor": key[1], "building": key[2], "price_krw": price,
                                    "evidence": {**source, "row_number": int(sale["NO"])}})
    recent = {key: entry for key, entry in comparable.items() if key[0] >= start.isoformat()}
    if len(recent) >= 2 or not extend_lookback:
        comparable = recent
    else:
        start = earliest
    confirmed = covered and len(comparable) >= 2
    minimum = min((entry["price_krw"] for entry in comparable.values()), default=None) if confirmed else None
    ratio = round(Decimal(deposit) * 100 / minimum, 2) if minimum is not None and deposit is not None else None
    return {"state": "reference" if ratio is not None else "unconfirmed",
            "reason": None if ratio is not None else ("sale_period_unconfirmed" if not covered
                                                      else "insufficient_comparable_sales" if not confirmed
                                                      else "deposit_unconfirmed"),
            "period": {"start": start.isoformat(), "end": day.isoformat()}, "minimum_reference_price_krw": minimum,
            "deposit_to_price_percent": float(ratio) if ratio is not None else None,
            "sales": [comparable[key] for key in sorted(comparable)]}


def compare_transaction(
    row: dict, source: dict, complexes: list[dict], sales: list[tuple[dict, dict]] | None = None,
    *, extend_sale_lookback: bool = False, sale_periods: list[tuple] = (),
) -> dict:
    day = transaction_date(row)
    key = identity(row["단지명"], row["시군구"], row["번지"], row["건축년도"])
    area = area_key(row["전용면적(㎡)"])
    matches = [entry for entry in complexes if key and key == entry["identity"]]
    same_month = [entry for entry in matches if entry["management_month"] == day.strftime("%Y-%m")]
    identities = {(entry["kapt_name"], entry["kapt_address"], entry["approval_year"]) for entry in matches}
    match = (same_month or matches)[0] if len(identities) == 1 and len(same_month) <= 1 else None
    management = None
    if match is None:
        reason = "complex_ambiguous" if matches else "complex_unconfirmed"
    elif area is None:
        reason = "exclusive_area_unconfirmed"
    elif not same_month:
        reason = "management_month_unconfirmed"
    else:
        fees = [fee for fee in match["amounts"] if area_key(fee["area_m2"]) == area]
        if (len(fees) == 1 and match["area_basis"] == "주거전용면적 기준"
                and type(fees[0].get("published_total_krw")) is int and fees[0]["published_total_krw"] >= 0):
            management = {**fees[0], "month": match["management_month"], "kind": "complex_area_reference",
                          "source": match["source"]}
            reason = None
        else:
            reason = "exclusive_area_fee_unconfirmed"
    monthly_rent = won(row["월세금(만원)"])
    monthly_cost = None
    monthly_cost_reason = reason
    if management is not None:
        if monthly_rent is None:
            monthly_cost_reason = "monthly_rent_unconfirmed"
        else:
            monthly_cost = monthly_rent + management["published_total_krw"]
    deposit = won(row["보증금(만원)"])
    result = {
        "complex_name": row["단지명"], "legal_district": row["시군구"], "lot": row["번지"],
        "exclusive_area_m2": row["전용면적(㎡)"], "contract_date": day.isoformat(),
        "contract_type": row["계약구분"] if row["계약구분"] not in ("", "-") else None,
        "lease_type": row["전월세구분"], "floor": row["층"], "deposit_krw": deposit,
        "monthly_rent_krw": monthly_rent,
        "transaction_evidence": {**source, "row_number": int(row["NO"])},
        "complex_match": {"state": "matched" if match else "unconfirmed",
                          "evidence": ({"name": match["kapt_name"], "legal_address": match["kapt_address"],
                                        "approval_year": match["approval_year"], "source": match["source"]}
                                       if match else None)},
        "management_fee": {"state": "reference" if management else "unconfirmed",
                           "reason": reason, "reference": management, "actual_household_krw": None},
        "monthly_cost": {"state": "reference" if monthly_cost is not None else "unconfirmed",
                         "rent_plus_management_krw": monthly_cost, "reason": monthly_cost_reason},
    }
    if sales is not None:
        result["sale_reference"] = sale_reference(row, day, deposit, sales, extend_lookback=extend_sale_lookback,
                                                  coverage=sale_periods)
    return result


def compare_sample(database, data_dir: Path, manifest_path: Path) -> Path:
    data_dir = data_dir.resolve()
    manifest_path = manifest_path.resolve()
    if not manifest_path.is_relative_to(data_dir):
        raise ValueError("비교 표본 목록은 설정된 데이터 폴더 안에 두세요")
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8-sig"))
    artifacts = {}

    def source(spec: dict, official_url: str):
        path = (manifest_path.parent / spec["file"]).resolve().relative_to(data_dir)
        digest = spec["sha256"]
        content = read_raw(data_dir, digest, relative_path=path)
        artifacts[digest] = (path.as_posix(), len(content))
        return content, {"official_url": official_url, "file": path.as_posix(), "sha256": digest}

    try:
        complexes = []
        for entry in manifest["reviewed_complexes"]:
            content, evidence = source(entry["kapt_csv"], KAPT_URL)
            check_reviewed_fees(entry, content)
            key = identity(entry["rent_name"], entry["rent_legal_district"], entry["lot"], entry["approval_year"])
            complexes.append({**entry, "identity": key, "source": evidence})
        sales = None
        coverage = []
        history = manifest.get("sale_history_exports", [])
        if "sale_exports" in manifest:
            sales = []
            for entry in [*manifest["sale_exports"], *history]:
                content, evidence = source(entry, RENT_URL)
                sales.extend((row, evidence) for row in transaction_csv(content, SALE_COLUMNS))
                if searched := sale_coverage(content):
                    coverage.append(searched)
        rows = []
        for entry in manifest["rent_exports"]:
            content, evidence = source(entry, RENT_URL)
            rows.extend(compare_transaction(row, evidence, complexes, sales, extend_sale_lookback=bool(history),
                                            sale_periods=coverage)
                        for row in rent_csv(content)
                        if row["주택유형"] == "아파트")
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("비교 표본 목록 또는 거래 행의 필수 항목을 확인하세요") from error

    payload = {"schema_version": 1,
               "review": {"file": manifest_path.relative_to(data_dir).as_posix(),
                          "sha256": sha256(manifest_bytes).hexdigest(), "date": manifest.get("reviewed_on")},
               "transactions": rows,
               "management_reference_count": sum(row["management_fee"]["state"] == "reference" for row in rows)}
    output = manifest_path.with_name("comparison.json")
    if output == manifest_path:
        raise ValueError("표본 목록 이름에는 comparison.json을 사용할 수 없습니다")
    with database:
        database.execute("BEGIN IMMEDIATE")
        for digest, (path, size) in artifacts.items():
            existing = database.execute("SELECT relative_path FROM raw_artifact WHERE sha256 = ?", (digest,)).fetchone()
            if existing is not None:
                read_raw(data_dir, digest, relative_path=existing[0])
            else:
                register_raw(database, digest, path, size)
    write_report_file(output, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return output
