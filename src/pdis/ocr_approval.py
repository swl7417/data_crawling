import json
import re
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


def read_approval(data_dir: Path, digest: str) -> dict:
    path = data_dir / "ocr_approved" / f"{digest}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return record if record.get("sha256") == digest and record.get("state") == "verified_visually" else {}


def prompt_field(label: str, page_count: int, parse) -> dict | None:
    while value := input(f"    {label} (Enter: 건너뜀) ").strip():
        try:
            parsed = parse(value)
        except ValueError:
            print("    값의 형식을 확인하세요.")
            continue
        while True:
            page = input(f"    원문 쪽수 1~{page_count} (Enter: 건너뜀) ").strip()
            if not page:
                return None
            if re.fullmatch(r"[0-9]{1,8}", page) and 1 <= int(page) <= page_count:
                return {"value": parsed, "page": int(page)}
            print("    원문에 있는 PDF 쪽 번호를 입력하세요.")
    return None


def parse_deadline(value: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value).isoformat()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", value):
        return datetime.fromisoformat(value).isoformat(timespec="minutes")
    raise ValueError("날짜 형식")


def parse_krw(value: str) -> int:
    if not re.fullmatch(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", value):
        raise ValueError("원 단위 금액 형식")
    return int(value.replace(",", ""))


def prompt_ocr_fields(page_count: int) -> dict:
    deadline = prompt_field("공고 전체 마감일 YYYY-MM-DD 또는 YYYY-MM-DD HH:MM", page_count, parse_deadline)
    fields = {"deadline": deadline} if deadline is not None else {}
    if unit_type := input("    임대정보 주택형 또는 호실 (Enter: 임대정보 건너뜀) ").strip():
        complex_name = input("    단지명 (Enter: 생략) ").strip()
        audience = input("    공급대상·적용 구분 (Enter: 미확인) ").strip()
        amounts = {}
        for key, label in (("deposit_krw", "보증금(원)"), ("monthly_rent_krw", "월세(원)")):
            amount = prompt_field(label, page_count, parse_krw)
            if amount is not None:
                amounts[key] = amount
        if amounts:
            fields["rent"] = {"complex": complex_name, "unit_type": unit_type, "audience": audience, **amounts}
    return fields


def save_approval(data_dir: Path, digest: str, archive: Path, official_url: str | None, fields: dict) -> None:
    path = data_dir / "ocr_approved" / f"{digest}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = read_approval(data_dir, digest)
    folder = archive.relative_to(data_dir).as_posix()
    if existing and (existing["archive_folder"], existing["official_url"]) != (folder, official_url):
        raise ValueError("같은 PDF의 기존 OCR 승인 기록이 다른 공고에 연결돼 있습니다")
    terms = {(row["complex"], row["unit_type"], row["audience"]): row for row in existing.get("rent", [])}
    if rent := fields.get("rent"):
        key = (rent["complex"], rent["unit_type"], rent["audience"])
        terms[key] = {**terms.get(key, {}), **rent}
    result = {"state": "verified_visually", "sha256": digest, "archive_folder": folder,
              "official_url": official_url, "deadline": fields.get("deadline", existing.get("deadline")),
              "rent": list(terms.values())}
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def apply_approval(result: dict, approval: dict) -> dict:
    def valid(field):
        return field and 1 <= field["page"] <= result.get("page_count", 0)

    windows = []
    if valid(deadline := approval.get("deadline")):
        windows.append({"start": "", "end": deadline["value"], "page": deadline["page"], "reviewed_ocr": True})
    rents = []
    for item in approval.get("rent", []):
        fields = {name: item[name] for name in ("deposit_krw", "monthly_rent_krw") if valid(item.get(name))}
        if fields:
            rents.append({"complex": item["complex"], "unit_type": item["unit_type"], "audience": item["audience"],
                          "page": next(iter(fields.values()))["page"], "reviewed_ocr": True,
                          "deposit_krw": fields.get("deposit_krw", {}).get("value"),
                          "monthly_rent_krw": fields.get("monthly_rent_krw", {}).get("value"),
                          "field_pages": {name: field["page"] for name, field in fields.items()}})
    return {**result, "application_windows": windows, "rent_terms": rents}
