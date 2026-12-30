import re
from datetime import date, time

PARSER_VERSION = 6
AREA_LABELS = ("전용면적", "주거전용")
APPLICATION_LABELS = {
    "청약접수", "인터넷접수", "신청접수", "신청기간", "접수기간", "인터넷청약", "인터넷신청", "인터넷신청접수",
}
DATE_TIME = re.compile(
    r"(?<!\d)(20\d{2}|[‘’'′]\s*\d{2})\s*[.년/-]\s*(\d{1,2})\s*[.월/-]\s*(\d{1,2})"
    r"(?:\s*[.일])?\s*(?:\([^)]{1,8}\))?\s+(\d{1,2}):(\d{2})(?!\d)"
)
DATE_WITHOUT_YEAR = r"(\d{1,2})\s*[.월/-]\s*(\d{1,2})(?:\s*[.일])?\s*(?:\([^)]{1,8}\))?"
SCHEDULE_TIME = r"\s*(\d{1,2})(?::(\d{2})|시(?!\s*\d{1,2}\s*분))"
SAME_YEAR_RANGE = re.compile(
    r"(?<!\d)(20\d{2}|[‘’'′]\s*\d{2})\s*[.년/-]\s*"
    + DATE_WITHOUT_YEAR + SCHEDULE_TIME + r"\s*[~∼～]\s*" + DATE_WITHOUT_YEAR + SCHEDULE_TIME
)
DAILY_HOURS_RANGE = re.compile(
    r"(?<!\d)(20\d{2}|[‘’'′]\s*\d{2})\s*[.년/-]\s*" + DATE_WITHOUT_YEAR
    + r"\s*[~∼～]\s*" + DATE_WITHOUT_YEAR + r"\s*\(\s*(\d{1,2}):(\d{2})\s*[~∼～]\s*(\d{1,2}):(\d{2})\s*\)"
)
DATE_RANGE = re.compile(
    r"(20\d{2})\.(\d{1,2})\.(\d{1,2})\.?(?:\([월화수목금토일]\))?[~∼～]"
    r"(?:(20\d{2})\.)?(\d{1,2})\.(\d{1,2})\.?(?:\([월화수목금토일]\))?"
)


def compact(value: str | None) -> str:
    return re.sub(r"\s+", "", value or "")


def column_index(headers: list[str], *labels: str) -> int | None:
    return next((index for index, header in enumerate(headers) if any(label in header for label in labels)), None)


def money_scale(header: str) -> int | None:
    if re.search(r"\(천원\)", header):
        return 1000
    if re.search(r"\(원\)", header):
        return 1
    return None


def read_amount(value: str, multiplier: int | None) -> int | None:
    if multiplier is not None and re.fullmatch(r"\d+|\d{1,3}(?:,\d{3})+", value):
        return int(value.replace(",", "")) * multiplier
    return None


def stacked_rents(audience: str, deposits: str, rents: str, deposit_scale: int, rent_scale: int) -> list[tuple]:
    audience = re.sub(r"소득無\s*\n청년\s*\n소득有", "청년(소득無)\n청년(소득有)", audience)
    audience = re.sub(r"\n[ \t]*/", "/", audience)
    audiences = audience.splitlines()
    deposit_lines = deposits.splitlines()
    rent_lines = rents.splitlines()
    if len(audiences) != len(deposit_lines) or len(audiences) != len(rent_lines):
        return []

    prices = []
    for label, deposit_line, rent_line in zip(audiences, deposit_lines, rent_lines):
        parts = [read_amount(part, deposit_scale) for part in deposit_line.split()]
        rent = read_amount(compact(rent_line), rent_scale)
        if len(parts) != 3 or None in parts or rent is None or not label.strip():
            return []
        total, down_payment, balance = parts
        if total != down_payment + balance:
            return []
        prices.append((label.strip(), total, rent))
    return prices


def merged_audiences(rows: list[list], audience: int, unit_type: int | None, priced_rows: set[int]) -> dict:
    labels_by_row = {}
    for index in priced_rows:
        cell = rows[index][audience] or ""
        labels = [" ".join(line.split()) for line in cell.splitlines()]
        if (compact(cell) == "청년계층" and audience + 1 < len(rows[index])
                and compact(rows[index][audience + 1]) == "소득無소득有"):
            labels = ["청년 계층(소득無)", "청년 계층(소득有)"]
        elif labels != ["대학생 계층", "청년 계층"]:
            continue
        group = [index]
        for next_index in range(index + 1, len(rows)):
            next_row = rows[next_index]
            if next_row[audience] or (unit_type is not None and next_row[unit_type]):
                break
            if next_index in priced_rows:
                group.append(next_index)
        labels_by_row.update(zip(group, labels if len(group) == len(labels) else [""] * len(group)))
    return labels_by_row


def aligned_audiences(rows: list[list], cells: list[list], audience: int, deposit: int,
                      priced_rows: set[int]) -> dict[int, str]:
    candidates = [(row[audience], bounds[audience]) for row, bounds in zip(rows, cells)
                  if row[audience] and bounds[audience]]
    labels = {}
    for index in priced_rows:
        bounds = cells[index][deposit]
        if bounds is None:
            continue
        terms = []
        for label, span in candidates:
            overlap = min(bounds[3], span[3]) - max(bounds[1], span[1])
            if overlap > 0 and overlap >= 0.5 * min(bounds[3] - bounds[1], span[3] - span[1]):
                terms.append(" ".join(label.split()))
        if terms:
            labels[index] = " / ".join(dict.fromkeys(terms))
    return labels


def row_context(
    rows: list[list[str | None]], page_number: int, table_number: int, *,
    complex_name: str = "", table_money_scale: int | None = None, cells: list[list] | None = None,
) -> tuple[list, list]:
    if not rows or len(rows[0]) < 3:
        return [], []
    headers = ["".join(compact(cell) for cell in column) for column in zip(*rows[:3])]
    area = column_index(headers, *AREA_LABELS)
    deposit = column_index(headers, "임대보증금")
    rent = column_index(headers, "월임대료")
    if area is None and (deposit is None or rent is None):
        return [], []
    # The first deposit/rent columns are the standard amounts in the supported tables.
    # A conversion-only column cannot stand in for a standard amount.
    if deposit is not None and "전환" in headers[deposit]:
        deposit = None
    if rent is not None and "전환" in headers[rent]:
        rent = None
    if deposit is not None and rent is not None:
        group = re.search(r"기본임대조건\((원|천원)\)", headers[deposit])
        if group:
            table_money_scale = 1000 if group[1] == "천원" else 1
    deposit_scale = (money_scale(headers[deposit]) or table_money_scale) if deposit is not None else None
    rent_scale = (money_scale(headers[rent]) or table_money_scale) if rent is not None else None
    has_deposit_breakdown = deposit is not None and (
        "임대보증금계" in headers[deposit]
        and deposit + 2 < len(headers)
        and "계약금" in headers[deposit + 1]
        and "잔금" in headers[deposit + 2]
    )
    indexes = {
        "complex": column_index(headers, "단지구분", "단지명", "지구명", "주택단지"),
        "unit_type": column_index(headers, "주택형", "공급형", "형별", "주택구분"),
        "application_type": column_index(headers, "청약구분"),
        "audience": column_index(headers, "공급대상", "신청대상", "공급구분", "신분요건", "적용구분"),
    }
    previous = dict.fromkeys(indexes, "")
    previous["complex"] = complex_name
    areas, prices = [], []
    amounts = [(
        read_amount(compact(row[deposit]), deposit_scale) if deposit is not None else None,
        read_amount(compact(row[rent]), rent_scale) if rent is not None else None,
    ) for row in rows]
    audience = indexes["audience"]
    priced_rows = {i for i, pair in enumerate(amounts) if None not in pair}
    split_labels = {}
    if audience is not None and deposit is not None:
        if cells is not None:
            split_labels.update(aligned_audiences(rows, cells, audience, deposit, priced_rows))
        split_labels.update(merged_audiences(rows, audience, indexes["unit_type"], priced_rows))
    for row_number, row in enumerate(rows, 1):
        area_value = compact(row[area]) if area is not None else ""
        won, monthly = amounts[row_number - 1]
        has_area = re.fullmatch(r"\d+(?:\.\d+)?", area_value) is not None
        terms = [(None, won, monthly)] if won is not None and monthly is not None else []
        if not terms and has_deposit_breakdown and audience is not None and deposit_scale and rent_scale:
            terms = stacked_rents(row[audience] or "", row[deposit] or "", row[rent] or "", deposit_scale, rent_scale)
        if not has_area and not terms:
            continue
        for label, index in indexes.items():
            if index is not None and row[index] is not None:
                previous[label] = " ".join(row[index].split())
                # The PDF table may split a compound Korean name over two lines.
                if label == "complex":
                    previous[label] = compact(row[index])
        if not previous["unit_type"]:
            continue
        evidence = {
            **previous, "page": page_number, "table": table_number, "row": row_number,
        }
        if has_area:
            areas.append({**evidence, "area_sqm": area_value})
        prices.extend({
            **evidence, "audience": split_labels.get(row_number - 1, label or evidence["audience"]),
            "deposit_krw": won, "monthly_rent_krw": monthly,
        } for label, won, monthly in terms)
    return areas, prices


def grouped_rents(rows: list[list], page_number: int, table_number: int, complex_name: str = "") -> tuple[list, list]:
    """Read tables that list several deposit options and name one of them the basic rental terms."""
    if len(rows) < 4:
        return [], []
    top, group, names = ([compact(cell) for cell in row] for row in rows[:3])
    basic = [index for index, label in enumerate(group) if label == "기본임대조건"]
    if (len(basic) != 1 or basic[0] + 1 >= len(names) or "임대조건(원)" not in top or "면적(㎡)" not in top
            or group.count("전용") != 1 or names[basic[0]:basic[0] + 2] != ["보증금", "월임대료"]):
        return [], []
    area, deposit = group.index("전용"), basic[0]
    areas, prices = [], []
    for row_number, row in enumerate(rows[3:], 4):
        size = compact(row[area])
        won, monthly = (read_amount(compact(row[index]), 1) for index in (deposit, deposit + 1))
        if not re.fullmatch(r"\d+(?:\.\d+)?", size) or won is None or monthly is None:
            continue
        evidence = {"complex": complex_name, "unit_type": f"전용 {size}㎡", "application_type": "", "audience": "",
                    "page": page_number, "table": table_number, "row": row_number}
        areas.append({**evidence, "area_sqm": size})
        prices.append({**evidence, "deposit_krw": won, "monthly_rent_krw": monthly})
    return areas, prices


def schedule_stamp(year: str, month: str, day: str, hour: str, minute: str | None) -> str:
    year_number = int(year.lstrip("‘’'′ "))
    day_value = date(year_number if year_number >= 2000 else 2000 + year_number, int(month), int(day))
    return f"{day_value}T{time(int(hour), int(minute or 0)).isoformat(timespec='minutes')}"


def application_window(cell: str | None, page_number: int, table_number: int, row_number: int) -> dict | None:
    raw = " ".join((cell or "").split())
    # An application column can contain online and in-person windows in the same cell.
    if re.search(r"인터넷.*?접수", raw):
        raw = re.split(r"[-–]?\s*현장\s*접수", raw, maxsplit=1)[0]
    ranges = list(SAME_YEAR_RANGE.finditer(raw))
    daily = list(DAILY_HOURS_RANGE.finditer(raw))
    try:
        if ranges:
            windows = {
                (schedule_stamp(year, *fields[:4]), schedule_stamp(year, *fields[4:]))
                for year, *fields in (match.groups() for match in ranges)
            }
            if len(windows) != 1:
                return None
            (start, end), = windows
            original = ranges[0].group()
        elif len(daily) == 1:
            year, month, day, end_month, end_day, hour, minute, end_hour, end_minute = daily[0].groups()
            start = schedule_stamp(year, month, day, hour, minute)
            end = schedule_stamp(year, end_month, end_day, end_hour, end_minute)
            original = daily[0].group()
        else:
            matches = list(DATE_TIME.finditer(raw))
            if len(matches) != 2:
                return None
            start, end = (schedule_stamp(*match.groups()) for match in matches)
            original = raw[matches[0].start():matches[1].end()]
    except ValueError:
        return None
    if start > end:
        return None
    window = {
        "start": start, "end": end, "original": original,
        "page": page_number, "table": table_number, "row": row_number,
    }
    if not ranges and len(daily) == 1:
        window["daily_hours"] = True
    return window


def date_window(cell: str | None, page_number: int, table_number: int, row_number: int) -> dict | None:
    """Read a cell that holds only a date range. The notice gives no time, so none is added."""
    match = DATE_RANGE.fullmatch(compact(cell))
    if match is None:
        return None
    year, month, day, end_year, end_month, end_day = match.groups()
    try:
        start = date(int(year), int(month), int(day))
        end = date(int(end_year or year), int(end_month), int(end_day))
    except ValueError:
        return None
    if start > end:
        return None
    return {"start": str(start), "end": str(end), "original": " ".join(cell.split()),
            "page": page_number, "table": table_number, "row": row_number}


def application_windows(rows: list[list[str | None]], page_number: int, table_number: int) -> list[dict]:
    if not rows:
        return []
    windows = []
    for row_number, row in enumerate(rows, 1):
        if row and compact(row[0]) in APPLICATION_LABELS:
            for cell in row[1:]:
                window = (application_window(cell, page_number, table_number, row_number)
                          or date_window(cell, page_number, table_number, row_number))
                if window:
                    windows.append(window)
                    break
    for column, header in enumerate(rows[0]):
        if compact(header) in APPLICATION_LABELS:
            for row_number, row in enumerate(rows[1:], 2):
                window = (application_window(row[column], page_number, table_number, row_number)
                          or date_window(row[column], page_number, table_number, row_number))
                if window:
                    windows.append(window)
                    break
    return windows


def complex_above_table(blocks: list[tuple], table_top: float) -> str:
    # Use only a nearby heading that names a complex and gives its Korean address.
    for block in reversed(blocks):
        if not 0 <= table_top - block[3] <= 20:
            continue
        heading = re.match(r"^\s*■\s*([^:\n]+?)\s*:\s*\S*도\s+\S+(?:시|군)", block[4])
        if heading:
            return heading.group(1).strip()
    return ""


def money_unit_above_table(blocks: list[tuple], table_top: float) -> int | None:
    for block in reversed(blocks):
        if 0 <= table_top - block[3] <= 20:
            unit = re.fullmatch(r"\(?단위[:：](원|천원)\)?", compact(block[4]))
            if unit:
                return 1000 if unit.group(1) == "천원" else 1
    return None


def supply_localities(rows: list[list], page: int) -> list[dict]:
    if len(rows) != 3 or [compact(row[0]) for row in rows] != ["구분", "모집단위", "모집인원"]:
        return []
    return [
        {"city": compact(city), "locality": compact(locality), "page": page}
        for city, locality, count in zip(*(row[1:] for row in rows))
        if re.fullmatch(r"[가-힣]+", compact(city)) and re.fullmatch(r"[가-힣0-9]+[동읍면리]", compact(locality))
        and compact(count).isdecimal()
    ]


def parse_pdf(raw: bytes) -> dict:
    try:
        import pymupdf
    except ImportError:
        raise ValueError("PDF 추출에는 PyMuPDF가 필요합니다 (python -m pip install PyMuPDF)") from None

    result = {"page_count": 0, "text_pages": 0, "areas": [], "rent_terms": [], "application_windows": [],
              "supply_localities": [], "rent_terms_deferred_pages": []}
    try:
        document = pymupdf.open(stream=raw, filetype="pdf")
    except pymupdf.FileDataError:
        raise ValueError("PDF 내부 형식을 읽을 수 없습니다") from None
    with document:
        if document.needs_pass:
            raise ValueError("암호가 설정된 PDF입니다")
        result["page_count"] = len(document)
        for number, page in enumerate(document, 1):
            content = compact(page.get_text())
            if not content:
                continue
            result["text_pages"] += 1
            if "계약시정확한임대조건별도안내" in content:
                result["rent_terms_deferred_pages"].append(number)
            relevant = (
                any(label in content for label in AREA_LABELS)
                or ("임대보증금" in content and "월임대료" in content)
                or ("접수" in content and re.search(r"\d{1,2}(?::\d{2}|시)", content))
                or (any(label in content for label in APPLICATION_LABELS) and DATE_RANGE.search(content))
                or ("모집단위" in content and "모집인원" in content)
            )
            if not relevant:
                continue
            tables = page.find_tables().tables
            blocks = page.get_text("blocks", sort=True) if tables else []
            for table_number, table in enumerate(tables, 1):
                rows = table.extract()
                table_top = table.bbox[1]
                areas, prices = row_context(
                    rows, number, table_number, complex_name=complex_above_table(blocks, table_top),
                    table_money_scale=money_unit_above_table(blocks, table_top),
                    cells=[row.cells for row in table.rows],
                )
                if not areas and not prices:
                    areas, prices = grouped_rents(rows, number, table_number, complex_above_table(blocks, table_top))
                result["areas"].extend(areas)
                result["rent_terms"].extend(prices)
                result["application_windows"].extend(application_windows(rows, number, table_number))
                result["supply_localities"].extend(supply_localities(rows, number))
    # Prefer stated times for the same date range while keeping separate date-only schedules.
    windows = result["application_windows"]
    timed_days = {(window["start"][:10], window["end"][:10]) for window in windows if len(window["end"]) > 10}
    result["application_windows"] = [
        window for window in windows if len(window["end"]) > 10
        or (window["start"], window["end"]) not in timed_days
    ]
    return result
