import json
import re
import unicodedata
from datetime import date
from pathlib import Path

from pdis.collection_settings import REGION_CODES


def latest_summary(reports: Path) -> Path:
    path = max(reports.glob("????-??-??_공고요약.json"), default=None)
    if path is None:
        raise ValueError("저장된 공고 요약이 없습니다. --report로 요약을 만든 뒤 조회하세요")
    return path


def normalized_label(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).split()).casefold()


def region_key(value: str) -> str:
    name = normalized_label(value)
    if name in REGION_CODES:
        return REGION_CODES[name]
    if len(name) > 1 and name.endswith(("시", "군", "구", "읍", "면", "동")):
        return name[:-1]
    return name


def query_summary(path: Path, region: str, audience: str, rank: int | None,
                  start: date | None, end: date | None) -> dict:
    if start and end and start > end:
        raise ValueError("접수 기간의 시작일은 종료일 이하여야 합니다")
    if not normalized_label(region) or not normalized_label(audience):
        raise ValueError("지역과 신청 유형을 입력하세요")
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(report, dict) or report.get("schema_version") != 1 or not isinstance(report.get("notices"), list):
        raise ValueError("지원하는 일일 요약 JSON 형식이 아닙니다")

    area, applicant = region_key(region), normalized_label(audience)
    matches, unconfirmed_dates = [], []
    supply_count = 0
    for notice in report["notices"]:
        section = region_key(notice["section"])
        regions = set(notice.get("region_codes", []))
        if section in REGION_CODES.values():
            regions.add(section)
        cities = {section, *(region_key(city) for city in notice.get("cities", []))} - regions
        for supply in notice.get("supply_types", []):
            supply_count += 1
            names = re.split(r"[\s,·/]+", supply["locality"])
            # 옥길지구 is a housing district, not a 구.
            stated = {region_key(name) for name in names if name not in REGION_CODES
                      and re.search(r"[가-힣](?:시|군|(?<!지)구)$", name)}
            named_cities = cities & {region_key(name) for name in names}
            places = stated | named_cities or cities
            if area not in regions | places and area != region_key(supply["locality"]):
                continue
            if applicant != normalized_label(supply["audience"]) or (rank is not None and rank != supply.get("priority")):
                continue
            application = supply["application"]
            given_start, given_end = application["start"], application["deadline"]
            opens = date.fromisoformat(given_start[:10]) if given_start else None
            closes = date.fromisoformat(given_end[:10]) if given_end else None
            if (start and closes and closes < start) or (end and opens and opens > end):
                continue

            item = {"title": notice["title"], "region": notice["section"], "official_url": notice["official_url"],
                    "source": notice["source"], "external_id": notice["external_id"], "supply_type": supply}
            dates_unconfirmed = (application["state"] == "unconfirmed" or (start is not None and closes is None)
                                 or (end is not None and opens is None))
            if (start is not None or end is not None) and dates_unconfirmed:
                unconfirmed_dates.append(item)
            else:
                matches.append(item)

    return {"summary_path": path.resolve().as_posix(), "summary_date": report.get("date"),
            "timezone": report.get("timezone"), "query": {"region": region, "audience": audience, "rank": rank,
                "start": start.isoformat() if start else None, "end": end.isoformat() if end else None},
            "coverage": {"notices": len(report["notices"]), "supply_types": supply_count},
            "match_count": len(matches), "matches": matches, "unconfirmed_dates": unconfirmed_dates}
