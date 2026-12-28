import csv
import io
import json
import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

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


def export_coverage(content: bytes, kind: str) -> tuple[tuple[str, ...], date, date] | None:
    """Return the district and contract dates that an unrestricted export was searched for."""
    conditions = {}
    for row in csv.reader(io.StringIO(decode_csv(content), newline="")):
        if TRANSACTION_COLUMNS.issubset(row):
            break
        name, separator, value = "".join(row).partition(" : ")
        if separator:
            conditions[name.strip()] = value.strip()
    period = re.fullmatch(r"(\d{4}-\d{2}-\d{2}) ~ (\d{4}-\d{2}-\d{2})", conditions.get("계약일자", ""))
    region = [conditions.get(name, "") for name in ("시도", "시군구", "읍면동")]
    if (not period or not all(region) or conditions.get("실거래구분") != f"아파트({kind})"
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


def row_identity(row: dict) -> tuple[str, str, str, str] | None:
    return identity(row["단지명"], row["시군구"], row["번지"], row["건축년도"])


def covered_complexes(entry: dict, rows: list[dict], searched: tuple) -> set[tuple]:
    """An export can be narrowed to one complex without saying so, so only listed or reviewed complexes count."""
    found = {row_identity(row) for row in rows}
    if scope := entry.get("complex_scope"):
        key = identity(scope["complex_name"], scope["legal_district"], scope["lot"], scope["build_year"])
        district = tuple(scope["legal_district"].split())
        if (key is None or district[:len(searched[0])] != searched[0] or not found <= {key}
                or any(not searched[1] <= transaction_date(row) <= searched[2] for row in rows)):
            raise ValueError("국토부 CSV가 확인한 단지 또는 조회 기간 범위와 다릅니다")
        return {key}
    return found - {None}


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
    amounts_krw: tuple[int | None, int | None] | None = None, management_lag_months: int = 0,
) -> dict:
    day = transaction_date(row)
    key = identity(row["단지명"], row["시군구"], row["번지"], row["건축년도"])
    area = area_key(row["전용면적(㎡)"])
    matches = [entry for entry in complexes if key and key == entry["identity"]]
    same_month = [entry for entry in matches if entry["management_month"] == day.strftime("%Y-%m")]
    month_reason = "management_month_unconfirmed"
    if management_lag_months:
        oldest = months_before(day, management_lag_months).strftime("%Y-%m")
        recent = [entry for entry in matches if oldest <= entry["management_month"] <= day.strftime("%Y-%m")]
        matching_area = [entry for entry in recent if any(area_key(fee["area_m2"]) == area for fee in entry["amounts"])]
        published = [entry for entry in (matching_area or recent)
                     if entry.get("publication") and entry["publication"]["available_on"] <= day.isoformat()]
        if recent and not published:
            month_reason = "management_publication_unconfirmed"
        newest = max((entry["management_month"] for entry in published), default=None)
        same_month = [entry for entry in published if entry["management_month"] == newest]
    identities = {(entry["kapt_name"], entry["kapt_address"], entry["approval_year"]) for entry in matches}
    match = (same_month or matches)[0] if len(identities) == 1 and len(same_month) <= 1 else None
    management = None
    if match is None:
        reason = "complex_ambiguous" if matches else "complex_unconfirmed"
    elif area is None:
        reason = "exclusive_area_unconfirmed"
    elif not same_month:
        reason = month_reason
    else:
        fees = [fee for fee in match["amounts"] if area_key(fee["area_m2"]) == area]
        if (len(fees) == 1 and match["area_basis"] == "주거전용면적 기준"
                and type(fees[0].get("published_total_krw")) is int and fees[0]["published_total_krw"] >= 0):
            management = {**fees[0], "month": match["management_month"], "kind": "complex_area_reference",
                          "source": match["source"]}
            if management_lag_months:
                management["publication"] = match["publication"]
            reason = None
        else:
            reason = "exclusive_area_fee_unconfirmed"
    deposit, monthly_rent = amounts_krw if amounts_krw is not None else (
        won(row["보증금(만원)"]), won(row["월세금(만원)"]),
    )
    monthly_cost = None
    monthly_cost_reason = reason
    if management is not None:
        if monthly_rent is None:
            monthly_cost_reason = "monthly_rent_unconfirmed"
        else:
            monthly_cost = monthly_rent + management["published_total_krw"]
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


@dataclass
class MarketSample:
    reviewed_complexes: list[dict]
    rents: list[tuple[dict, dict]]
    sales: list[tuple[dict, dict]] | None
    sale_periods: dict[tuple, list[tuple]]
    rent_periods: dict[tuple, list[tuple]]
    extend_sale_lookback: bool
    review: dict
    artifacts: dict[str, tuple[str, int]]


def reviewed_publication(entry: dict, content: bytes) -> dict | None:
    """Read when a fee was public from a review of the same complex and fee month.

    The publication date comes first. Without one, the day the reviewer held this exact fee file is an upper bound.
    """
    try:
        review = json.loads(content.decode("utf-8-sig"))
        complex_info = review["complex"]
        if (complex_info["name"], complex_info["legal_address"]) != (entry["kapt_name"], entry["kapt_address"]):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return published_publication(entry, review) or observed_publication(entry, review)


def published_publication(entry: dict, review: dict) -> dict | None:
    try:
        publication = review["web_publication"]
        published_on = date.fromisoformat(publication["published_on"]).isoformat()
        official_url = publication["official_url"]
        url = urlsplit(official_url)
        month = entry["management_month"]
        if publication["occurrence_month"] != month or published_on[:7] < month:
            return None
        if (url.scheme, url.netloc) != ("https", "www.k-apt.go.kr"):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return {"basis": "published_on", "available_on": published_on, "published_on": published_on,
            "official_url": official_url}


def observed_publication(entry: dict, review: dict) -> dict | None:
    try:
        observed_on = date.fromisoformat(review["observed_on_kst"]).isoformat()
        month = entry["management_month"]
        digest = entry["kapt_csv"]["sha256"]
        held = any(item["occurrence_month"] == month and item["web"]["evidence"]["sha256"] == digest
                   for item in review["months"])
    except (KeyError, TypeError, ValueError):
        return None
    if not held or observed_on[:7] < month:
        return None
    return {"basis": "observed_on", "available_on": observed_on}


def load_market_sample(data_dir: Path, manifest_path: Path, *, require_sale_scope: bool = False) -> MarketSample:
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
            publication = None
            if spec := entry.get("publication_review"):
                try:
                    review_content, review_evidence = source(spec, KAPT_URL)
                except OSError:
                    raise ValueError("K-apt 공개 근거 파일이 없거나 기록된 해시와 다릅니다 | "
                                     f"{entry['kapt_name']} {entry['management_month']}") from None
                if reviewed := reviewed_publication(entry, review_content):
                    publication = {**review_evidence, **reviewed}
            complexes.append({**entry, "identity": key, "source": evidence, "publication": publication})
        sales = None
        sale_periods = {}
        rent_periods = {}
        history = manifest.get("sale_history_exports", [])
        if "sale_exports" in manifest:
            sales = []
            for entry in [*manifest["sale_exports"], *history]:
                content, evidence = source(entry, RENT_URL)
                sale_rows = list(transaction_csv(content, SALE_COLUMNS))
                searched = export_coverage(content, "매매")
                scope = entry.get("complex_scope")
                if require_sale_scope and (not scope or searched is None):
                    continue
                if searched is not None:
                    for key in covered_complexes(entry, sale_rows, searched):
                        sale_periods.setdefault(key, []).append(searched)
                    if require_sale_scope:
                        evidence = {**evidence, "complex_scope": scope, "searched_period": {
                            "start": searched[1].isoformat(), "end": searched[2].isoformat(),
                        }}
                sales.extend((row, evidence) for row in sale_rows)
        rents = []
        for entry in manifest["rent_exports"]:
            content, evidence = source(entry, RENT_URL)
            rent_rows = [row for row in rent_csv(content) if row["주택유형"] == "아파트"]
            rents.extend((row, evidence) for row in rent_rows)
            if searched := export_coverage(content, "전월세"):
                for key in covered_complexes(entry, rent_rows, searched):
                    rent_periods.setdefault(key, []).append(searched)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("비교 표본 목록 또는 거래 행의 필수 항목을 확인하세요") from error

    review = {"file": manifest_path.relative_to(data_dir).as_posix(),
              "sha256": sha256(manifest_bytes).hexdigest(), "date": manifest.get("reviewed_on")}
    return MarketSample(complexes, rents, sales, sale_periods, rent_periods, bool(history), review, artifacts)


def compare_sample(database, data_dir: Path, manifest_path: Path) -> Path:
    sample = load_market_sample(data_dir, manifest_path)
    rows = [compare_transaction(row, evidence, sample.reviewed_complexes, sample.sales,
                                extend_sale_lookback=sample.extend_sale_lookback,
                                sale_periods=sample.sale_periods.get(row_identity(row), []))
            for row, evidence in sample.rents]
    payload = {"schema_version": 1, "review": sample.review,
               "transactions": rows,
               "management_reference_count": sum(row["management_fee"]["state"] == "reference" for row in rows)}
    output = manifest_path.with_name("comparison.json")
    if output == manifest_path:
        raise ValueError("표본 목록 이름에는 comparison.json을 사용할 수 없습니다")
    with database:
        database.execute("BEGIN IMMEDIATE")
        for digest, (path, size) in sample.artifacts.items():
            existing = database.execute("SELECT relative_path FROM raw_artifact WHERE sha256 = ?", (digest,)).fetchone()
            if existing is not None:
                read_raw(data_dir, digest, relative_path=existing[0])
            else:
                register_raw(database, digest, path, size)
    write_report_file(output, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return output
