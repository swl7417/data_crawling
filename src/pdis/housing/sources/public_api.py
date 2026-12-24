import json
import re
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree


class ResponseError(ValueError):
    """A response could not be accepted as a complete page."""


@dataclass(frozen=True)
class ApiSource:
    code: str
    provider: str
    document: str
    endpoint: str
    key_variable: str


SOURCES = {
    "lh": ApiSource(
        "lh", "한국토지주택공사", "https://www.data.go.kr/data/15058530/openapi.do",
        "https://apis.data.go.kr/B552555/lhLeaseNoticeInfo1/lhLeaseNoticeInfo1",
        "PDIS_LH_SERVICE_KEY",
    ),
    "myhome": ApiSource(
        "myhome", "국토교통부", "https://www.data.go.kr/data/15108420/openapi.do",
        "https://apis.data.go.kr/1613000/HWSPR02/rsdtRcritNtcList", "PDIS_MYHOME_SERVICE_KEY",
    ),
    "ih": ApiSource(
        "ih", "인천도시공사", "https://www.data.go.kr/data/15149725/openapi.do",
        "https://apis.data.go.kr/B552831/ih_v1/slls-posts_v1", "PDIS_IH_SERVICE_KEY",
    ),
    "applyhome": ApiSource(
        "applyhome", "한국부동산원", "https://www.data.go.kr/data/15098547/openapi.do",
        "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getPblPvtRentLttotPblancDetail",
        "PDIS_APPLYHOME_SERVICE_KEY",
    ),
    "hug_api": ApiSource(
        "hug_api", "주택도시보증공사", "https://www.data.go.kr/data/15139525/fileData.do",
        "https://api.odcloud.kr/api/15139525/v1/uddi:16ea3337-4d97-4e40-a696-9e4a117b7c78",
        "PDIS_HUG_API_SERVICE_KEY",
    ),
    "sh_api": ApiSource(
        "sh_api", "서울주택도시개발공사", "https://www.data.go.kr/data/15170548/fileData.do",
        "https://api.odcloud.kr/api/15170548/v1/uddi:37639b43-c741-4e23-85cb-fbdd679f5606",
        "PDIS_SH_API_SERVICE_KEY",
    ),
}
ODCLOUD_SOURCES = {"applyhome", "hug_api", "sh_api"}


@dataclass(frozen=True)
class Query:
    start: date
    end: date
    region: str | None = None
    housing_type: str | None = None
    page_size: int = 10
    max_pages: int = 10
    regions: tuple[str, ...] = ()

    def parameters(self, source: str, page: int) -> dict:
        if source in ODCLOUD_SOURCES:
            return {"page": page, "perPage": self.page_size, "returnType": "JSON"}
        if source == "lh":
            params = {
                "PAGE": page, "PG_SZ": self.page_size, "PAN_ST_DT": self.start.strftime("%Y%m%d"),
                "PAN_ED_DT": self.end.strftime("%Y%m%d"), "CNP_CD": self.region,
                "UPP_AIS_TP_CD": self.housing_type,
            }
        elif source == "myhome":
            params = {
                "pageNo": page, "numOfRows": self.page_size, "brtcCode": self.region,
                "yearMtBegin": self.start.strftime("%Y%m"), "yearMtEnd": self.end.strftime("%Y%m"),
            }
        else:
            params = {
                "pageNo": page, "numOfRows": self.page_size,
                "startCrtrYmd": self.start.isoformat(), "endCrtrYmd": self.end.isoformat(),
                "seNm": self.housing_type,
            }
        return {key: value for key, value in params.items() if value is not None}


@dataclass(frozen=True)
class ApiPage:
    records: list[dict]
    total: int
    result_code: str


def code_value(value: object) -> str:
    return str(value) if isinstance(value, (str, int)) and re.fullmatch(r"[A-Za-z0-9_-]{1,12}", str(value)) else "unknown"


def count(value: object) -> int:
    if isinstance(value, (str, int)) and re.fullmatch(r"[0-9]{1,12}", str(value)):
        return int(value)
    raise ResponseError("missing or invalid pagination count")


def records(value: object, total: int) -> list[dict]:
    if total == 0 and value in (None, "", []):
        return []
    if not isinstance(value, list) or not all(isinstance(record, dict) for record in value):
        raise ResponseError("unexpected record list")
    return value


def decode_response(raw: bytes) -> object:
    try:
        return json.loads(raw)
    except (UnicodeError, json.JSONDecodeError):
        try:
            root = ElementTree.fromstring(raw)
        except ElementTree.ParseError:
            raise ResponseError("expected a JSON API response") from None
        result = root.findtext(".//returnReasonCode") or root.findtext(".//resultCode")
        if result:
            raise ResponseError(f"gateway result {code_value(result)}") from None
        raise ResponseError("expected JSON, received XML") from None


def parse_page(
    source: str, raw: bytes, page: int, page_size: int, *, request_params: dict | None = None,
) -> ApiPage:
    decoded = decode_response(raw)
    if source in ODCLOUD_SOURCES:
        if not isinstance(decoded, dict) or "data" not in decoded:
            raise ResponseError("missing open-data response body")
        if count(decoded.get("page")) != page or count(decoded.get("perPage")) != page_size:
            raise ResponseError("API returned an unexpected page number or size")
        total = count(decoded.get("matchCount"))
        if total != count(decoded.get("totalCount")):
            raise ResponseError("unfiltered open-data count does not match the dataset total")
        items = records(decoded.get("data"), total)
        if count(decoded.get("currentCount")) != len(items):
            raise ResponseError("open-data page count does not match its records")
        result_code = "00"
    elif source == "lh":
        if not isinstance(decoded, list) or not all(isinstance(item, dict) for item in decoded):
            raise ResponseError("unexpected LH response envelope")
        result = next((item for item in decoded if "resHeader" in item), None)
        if result is None:
            raise ResponseError("missing LH result header")
        headers = records(result.get("resHeader"), 1)
        if len(headers) != 1:
            raise ResponseError("unexpected LH result header")
        result_code = code_value(headers[0].get("SS_CODE"))
        if result_code != "Y":
            raise ResponseError(f"LH result {result_code}")
        schedule = next((item["dsSch"] for item in decoded if "dsSch" in item), [])
        echoed = {}
        if schedule:
            echoed = records(schedule, 1)[0]
            if count(echoed.get("PAGE")) != page or count(echoed.get("PG_SZ")) != page_size:
                raise ResponseError("LH returned an unexpected page number or size")
        if request_params is not None and any(
            clean(echoed.get(name)) != request_params[name] for name in ("PAN_ST_DT", "PAN_ED_DT")
        ):
            raise ResponseError("LH did not confirm the requested announcement date range")
        items = records(result.get("dsList"), 0)
        if not items and "dsList" not in result:
            raise ResponseError("missing LH record list")
        totals = {count(item.get("ALL_CNT")) for item in items}
        if len(totals) > 1:
            raise ResponseError("inconsistent LH total count")
        total = totals.pop() if totals else 0
    else:
        if not isinstance(decoded, dict):
            raise ResponseError("unexpected API response envelope")
        envelope = decoded.get("response", decoded)
        if not isinstance(envelope, dict) or not isinstance(envelope.get("header"), dict):
            raise ResponseError("missing API result header")
        result_code = code_value(envelope["header"].get("resultCode"))
        if source == "myhome" and result_code == "03" and page == 1:
            return ApiPage([], 0, result_code)
        if result_code != ("200" if source == "ih" else "00"):
            raise ResponseError(f"{source} result {result_code}")
        body = envelope.get("body")
        if not isinstance(body, dict):
            raise ResponseError("missing API result body")
        total = count(body.get("totalCount"))
        if count(body.get("pageNo")) != page or count(body.get("numOfRows")) != page_size:
            raise ResponseError("API returned an unexpected page number or size")
        if source == "ih":
            items = body.get("posts")
        else:
            items = body.get("item", body.get("items"))
            if isinstance(items, dict):
                items = items["item"] if "item" in items else [items]
                if isinstance(items, dict):
                    items = [items]
        items = records(items, total)

    expected = min(page_size, max(total - (page - 1) * page_size, 0))
    if len(items) != expected:
        raise ResponseError("page record count does not match the reported total")
    return ApiPage(items, total, result_code)


@dataclass(frozen=True)
class NoticeRecord:
    external_id: str
    unit_id: str
    fields: dict


def clean(value: object) -> str | None:
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return str(value).strip() or None
    return None


def iso_day(value: object) -> str | None:
    raw = clean(value)
    if raw is None:
        return None
    if re.fullmatch(r"[0-9]{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw.replace(".", "-")).isoformat()
    except ValueError:
        raise ResponseError("invalid notice date") from None


def include_notice(source: str, record: NoticeRecord, query: Query) -> bool:
    if source not in {"applyhome", "sh_api"}:
        return True
    fields = record.fields
    posted = fields["announced_date"]
    if not posted:
        raise ResponseError("notice is missing its announcement date")
    if not query.start.isoformat() <= posted <= query.end.isoformat():
        return False
    if source == "sh_api":
        title = re.sub(r"\s+", "", fields["title"])
        return any(label in title for label in (
            "입주자모집", "입주대상자모집", "예비입주자모집", "공공임대모집",
        )) and not any(label in title for label in ("서류심사", "당첨자발표", "채용"))
    regions = query.regions or ((query.region,) if query.region else ())
    if not regions:
        return True
    name = fields["region"] or (fields["address"] or "").split(" ", 1)[0]
    if not name:
        raise ResponseError("notice is missing its supply region")
    code = {"서울": "11", "서울특별시": "11", "경기": "41", "경기도": "41", "인천": "28", "인천광역시": "28"}
    return code.get(name) in regions


def notice_record(source: str, row: dict) -> NoticeRecord:
    unit_id = ""
    if source == "lh":
        external = clean(row.get("PAN_ID"))
        agency = clean(row.get("CCR_CNNT_SYS_DS_CD"))
        external = f"{agency}:{external}" if external and agency else None
        fields = {
            "title": clean(row.get("PAN_NM")), "url": clean(row.get("DTL_URL")),
            "region": clean(row.get("CNP_CD_NM")), "status": clean(row.get("PAN_SS")),
            "category": clean(row.get("AIS_TP_CD_NM")), "provider": SOURCES[source].provider,
            "supply_info_code": clean(row.get("SPL_INF_TP_CD")),
            "category_code": clean(row.get("UPP_AIS_TP_CD")),
            "subcategory_code": clean(row.get("AIS_TP_CD")),
            "announced_date": iso_day(row.get("PAN_NT_ST_DT") or row.get("PAN_DT")),
            "application_end_date": iso_day(row.get("CLSG_DT")),
        }
    elif source == "myhome":
        external = clean(row.get("pblancId"))
        house_serial = clean(row.get("houseSn"))
        if house_serial and house_serial.strip("0"):
            unit_id = house_serial
        else:
            canonical_row = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            unit_id = "row:" + sha256(canonical_row.encode("utf-8")).hexdigest()
        fields = {
            "title": clean(row.get("pblancNm")), "url": clean(row.get("pcUrl") or row.get("url")),
            "publisher_url": clean(row.get("url")), "provider": clean(row.get("suplyInsttNm")),
            "region": clean(row.get("brtcNm")), "district": clean(row.get("signguNm")),
            "complex": clean(row.get("hsmpNm")), "address": clean(row.get("fullAdres")),
            "parcel_id": clean(row.get("pnu")),
            "status": clean(row.get("sttusNm")), "category": clean(row.get("suplyTyNm")),
            "announced_date": iso_day(row.get("rcritPblancDe")),
            "application_start_date": iso_day(row.get("beginDe")),
            "application_end_date": iso_day(row.get("endDe")),
            "source_house_serial": house_serial,
            "supply_count": count(row["sumSuplyCo"]) if clean(row.get("sumSuplyCo")) is not None else None,
            "lease_supply_count": count(row["suplyHoCo"]) if clean(row.get("suplyHoCo")) is not None else None,
            "deposit_krw": count(row["rentGtn"]) if clean(row.get("rentGtn")) is not None else None,
            "rent_krw": count(row["mtRntchrg"]) if clean(row.get("mtRntchrg")) is not None else None,
        }
    elif source == "applyhome":
        housing = clean(row.get("HOUSE_MANAGE_NO"))
        publication = clean(row.get("PBLANC_NO"))
        external = f"{housing}:{publication}" if housing and publication else None
        fields = {
            "title": clean(row.get("HOUSE_NM")), "url": clean(row.get("PBLANC_URL")),
            "publisher_url": clean(row.get("HMPG_ADRES")), "provider": clean(row.get("BSNS_MBY_NM")),
            "region": clean(row.get("SUBSCRPT_AREA_CODE_NM")), "address": clean(row.get("HSSPLY_ADRES")),
            "category": clean(row.get("HOUSE_DETAIL_SECD_NM") or row.get("HOUSE_SECD_NM")),
            "category_code": clean(row.get("SEARCH_HOUSE_SECD")),
            "announced_date": iso_day(row.get("RCRIT_PBLANC_DE")),
            "application_start_date": iso_day(row.get("SUBSCRPT_RCEPT_BGNDE")),
            "application_end_date": iso_day(row.get("SUBSCRPT_RCEPT_ENDDE")),
            "supply_count": count(row["TOT_SUPLY_HSHLDCO"]) if clean(row.get("TOT_SUPLY_HSHLDCO")) else None,
        }
    elif source == "sh_api":
        title, department = clean(row.get("제목")), clean(row.get("부서명"))
        posted = iso_day(row.get("공고일"))
        identity = json.dumps([posted, department, title], ensure_ascii=False)
        external = sha256(identity.encode("utf-8")).hexdigest() if posted and title else None
        fields = {
            "title": title, "department": department, "description": clean(row.get("내용")),
            "region": "서울", "announced_date": posted, "provider": SOURCES[source].provider,
            "dataset_url": SOURCES[source].document,
        }
    elif source == "ih":
        url = clean(row.get("link"))
        try:
            params = parse_qs(urlsplit(url).query) if url else {}
        except ValueError:
            params = {}
        board = params.get("bcd", [""])[0]
        sequence = params.get("msg_seq", [""])[0]
        external = f"{board}:{sequence}" if board and sequence else None
        fields = {
            "title": clean(row.get("sj")), "url": url, "provider": SOURCES[source].provider,
            "category": clean(row.get("tyNm")), "section": clean(row.get("seNm")),
            "announced_date": iso_day(row.get("crtYmd")),
        }
    else:
        raise ResponseError(f"{source} is not a notice-list source")
    if external is None or fields["title"] is None:
        raise ResponseError("notice is missing a stable ID or title")
    return NoticeRecord(external, unit_id, fields)
