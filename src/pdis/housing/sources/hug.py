import csv
import io
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from typing import Callable
import re

CODE = "hug"
PROVIDER = "주택도시보증공사"
DATASET_URL = "https://www.data.go.kr/data/15139525/fileData.do"
PARSER_VERSION = 1


class HugFormatError(ValueError):
    """The file does not match the HUG public CSV contract."""


def parse_area(value: str) -> str:
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) is None or Decimal(value) <= 0:
        raise ValueError("invalid area")
    return value


def parse_deposit(value: str) -> int:
    if re.fullmatch(r"[0-9]+", value) is None:
        raise ValueError("invalid deposit")
    amount = int(value)
    if amount > 2**63 - 1:
        raise ValueError("deposit exceeds SQLite integer range")
    return amount


def parse_date(value: str) -> str:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        raise ValueError("expected an ISO local date")
    return date.fromisoformat(value).isoformat()


def parse_time(value: str) -> str:
    if re.fullmatch(r"[0-9]{2}:[0-9]{2}(?::[0-9]{2})?", value) is None:
        raise ValueError("expected local time")
    time.fromisoformat(value)
    return value


FieldParser = Callable[[str], str | int]
COLUMNS: tuple[tuple[str, FieldParser], ...] = (
    ("모집공고일자", parse_date),
    ("모집공고시작시간", parse_time),
    ("청약접수시작일자", parse_date),
    ("청약접수시작시간", parse_time),
    ("청약접수종료일자", parse_date),
    ("청약접수종료시간", parse_time),
    ("당첨예정발표일자", parse_date),
    ("서류제출대상자발표일자", parse_date),
    ("지역구분명", str),
    ("지역상세구분코드명", str),
    ("전용면적(제곱미터)", parse_area),
    ("임대보증금액(원)", parse_deposit),
    ("주택형태", str),
    ("계약시작일자", parse_date),
    ("계약종료일자", parse_date),
)
HEADERS = tuple(label for label, _ in COLUMNS)


@dataclass
class HugSnapshot:
    encoding: str
    rows: list[tuple[int, tuple[str | int | None, ...]]] = field(default_factory=list)
    issues: list[tuple[int, str]] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.issues:
            return "partial" if self.rows else "failed"
        return "success" if self.rows else "empty"


def parse_csv(raw: bytes) -> HugSnapshot:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            content = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise HugFormatError("expected UTF-8 or CP949") from None

    snapshot = HugSnapshot(encoding)
    reader = csv.reader(io.StringIO(content, newline=""), strict=True)
    try:
        header = [value.strip() for value in next(reader, [])]
        if len(header) != len(HEADERS) or set(header) != set(HEADERS):
            raise HugFormatError("unexpected HUG CSV header")
        indices = [header.index(label) for label in HEADERS]

        # Record numbers include the header. A quoted field can span multiple physical lines.
        for record_number, row in enumerate(reader, start=2):
            if not row:
                continue
            if len(row) != len(header):
                snapshot.issues.append((record_number, "unexpected column count"))
                continue
            if not any(value.strip() for value in row):
                snapshot.issues.append((record_number, "empty record"))
                continue
            values = []
            for index, (label, convert) in zip(indices, COLUMNS):
                value = row[index].strip()
                try:
                    values.append(convert(value) if value else None)
                except ValueError:
                    snapshot.issues.append((record_number, f"invalid value in {label}"))
                    break
            else:
                snapshot.rows.append((record_number, tuple(values)))
    except csv.Error as error:
        raise HugFormatError(f"malformed CSV near physical line {reader.line_num}") from error
    return snapshot


def parse_api_rows(rows: list[dict]) -> HugSnapshot:
    snapshot = HugSnapshot("json")
    # Keep the existing snapshot's numbering, which reserves record 1 for the header.
    for record_number, row in enumerate(rows, 2):
        if any(label not in row for label in HEADERS):
            snapshot.issues.append((record_number, "unexpected HUG API columns"))
            continue
        values = []
        for label, convert in COLUMNS:
            raw = row[label]
            value = "" if raw is None else str(raw).strip()
            try:
                values.append(convert(value) if value else None)
            except ValueError:
                snapshot.issues.append((record_number, f"invalid value in {label}"))
                break
        else:
            if any(value is not None for value in values):
                snapshot.rows.append((record_number, tuple(values)))
            else:
                snapshot.issues.append((record_number, "empty record"))
    return snapshot
