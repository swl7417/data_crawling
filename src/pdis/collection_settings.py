import re
from configparser import ConfigParser, Error
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from pdis.housing.sources.public_api import Query, SOURCES
from pdis.public_notices import BOARDS, WEB_SOURCES
from pdis.regions import REGION_CODES, REGION_NAMES


@dataclass(frozen=True)
class CollectionSettings:
    data_dir: Path
    inbox_dir: Path
    api_config: Path
    jobs: tuple[tuple[str, Query], ...]
    priority_cities: tuple[str, ...]
    regions: tuple[str, ...]
    start: date
    end: date
    date_mode: str
    gmuc_max_pages: int = 0
    public_boards: tuple[str, ...] = ()
    board_max_pages: int = 0
    pdf_report: bool = False


def comma_list(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))


def region_codes(value: str) -> tuple[str, ...]:
    codes = []
    for region in comma_list(value):
        if region == "수도권":
            codes.extend(REGION_NAMES)
        elif region in REGION_CODES:
            codes.append(REGION_CODES[region])
        elif re.fullmatch(r"[0-9]{2}", region):
            codes.append(region)
        else:
            raise ValueError(f"지원하는 시·도 이름 또는 두 자리 코드를 regions에 입력하세요 ({region})")
    if not codes:
        raise ValueError("regions에 검색할 시·도를 하나 이상 입력하세요")
    return tuple(dict.fromkeys(codes))


def priority_names(value: str, regions: tuple[str, ...]) -> tuple[str, ...]:
    """Keep cities as written; name a 시·도 the way the summary does and drop those that are not collected."""
    names = []
    for name in comma_list(value):
        codes = list(REGION_NAMES) if name == "수도권" else [REGION_CODES[name]] if name in REGION_CODES else None
        names.extend([name] if codes is None else (REGION_NAMES[code] for code in codes if code in regions))
    return tuple(dict.fromkeys(names))


def date_range(config: ConfigParser, today: date) -> tuple[date, date, str]:
    explicit_mode = config.has_section("period")
    period = config["period"] if explicit_mode else config["collection"]
    fixed_start = period.get("start_date", "").strip()
    fixed_end = period.get("end_date", "").strip()
    mode = period.get("mode", "rolling").strip().lower() if explicit_mode else (
        "fixed" if fixed_start else "rolling"
    )
    if mode not in {"rolling", "fixed"}:
        raise ValueError("[period] mode에는 rolling 또는 fixed를 입력하세요")
    if explicit_mode and mode == "fixed" and not (fixed_start and fixed_end):
        raise ValueError("fixed 모드에서는 start_date와 end_date를 모두 입력하세요")
    try:
        end = date.fromisoformat(fixed_end) if fixed_end and (mode == "fixed" or not explicit_mode) else today
        start = date.fromisoformat(fixed_start) if mode == "fixed" else end - timedelta(
            days=period.getint("lookback_days", 45) - 1
        )
    except (ValueError, OverflowError):
        raise ValueError("날짜는 YYYY-MM-DD 형식으로, 조회 일수는 정수로 입력하세요") from None
    if start > end:
        raise ValueError("조회 일수는 양수이고, 시작일은 종료일 이하여야 합니다")
    return start, end, mode


def load_settings(path: Path, project_root: Path, today: date) -> CollectionSettings:
    config = ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8-sig") as stream:
            config.read_file(stream)
    except (OSError, Error, UnicodeError) as error:
        raise ValueError(f"수집 설정 파일을 읽을 수 없습니다 ({path.name}, {type(error).__name__})") from None
    if not config.has_section("collection"):
        raise ValueError("설정 파일에 [collection] 섹션이 필요합니다")

    general = config["collection"]
    enabled = comma_list(general.get("sources", "lh,myhome,ih"))
    regions = region_codes(general.get("regions", "수도권"))
    lh_types = comma_list(config.get("lh", "types", fallback="06,13"))
    ih_sections = comma_list(config.get("ih", "sections", fallback=""))
    if not enabled or any(code not in SOURCES and code not in WEB_SOURCES and code != "gmuc" for code in enabled):
        raise ValueError("sources에는 lh, myhome, ih, gmuc, applyhome, hug_api, sh_api, gh, sh_portal을 지정하세요")
    if "lh" in enabled and (not lh_types or any(re.fullmatch(r"[0-9]{2}", code) is None for code in lh_types)):
        raise ValueError("[lh] types에는 두 자리 공고 유형 코드를 지정하세요")

    start, end, mode = date_range(config, today)
    try:
        page_size = int(config.get("limits", "page_size", fallback=general.get("page_size", "20")))
        max_pages = int(config.get("limits", "max_pages", fallback=general.get("max_pages", "25")))
        hug_max_pages = config.getint("hug_api", "max_pages", fallback=60) if "hug_api" in enabled else 60
    except ValueError:
        raise ValueError("페이지 설정은 정수로 입력하세요") from None
    try:
        pdf_report = config.getboolean("report", "pdf", fallback=False)
    except ValueError:
        raise ValueError("[report] pdf에는 yes 또는 no를 입력하세요") from None
    if not 1 <= page_size <= 100 or min(max_pages, hug_max_pages) < 1:
        raise ValueError("페이지 크기는 1~100, 최대 페이지는 양수로 입력하세요")

    jobs = []
    gmuc_max_pages = max_pages if "gmuc" in enabled and "41" in regions else 0
    public_boards = tuple(
        board.name for board in BOARDS
        if board.source in enabled and ("41" if board.section else "11") in regions
    )
    for code in enabled:
        if code == "gmuc" or code in WEB_SOURCES:
            continue
        if code == "applyhome":
            jobs.append((code, Query(start, end, page_size=page_size, max_pages=max_pages, regions=regions)))
            continue
        if code == "hug_api":
            jobs.append((code, Query(start, end, page_size=100, max_pages=hug_max_pages)))
            continue
        if code == "sh_api":
            if "11" in regions:
                jobs.append((code, Query(start, end, region="11", page_size=page_size, max_pages=max_pages)))
            continue
        if code == "ih":
            if "28" in regions:
                for section in ih_sections or (None,):
                    jobs.append((code, Query(start, end, housing_type=section, page_size=page_size, max_pages=max_pages)))
            continue
        for region in regions:
            for housing_type in lh_types if code == "lh" else (None,):
                jobs.append((code, Query(start, end, region, housing_type, page_size, max_pages)))
    if not jobs and not gmuc_max_pages and not public_boards:
        raise ValueError("실행할 조회가 없습니다. iH는 인천, GH·gmuc는 경기, SH는 서울을 조회합니다")

    data_dir = project_root / (
        config.get("paths", "data_dir", fallback=general.get("data_dir", "")).strip() or "data"
    )
    inbox_dir = config.get("paths", "inbox_dir", fallback="").strip()
    return CollectionSettings(
        data_dir=data_dir,
        inbox_dir=project_root / inbox_dir if inbox_dir else data_dir / "inbox",
        api_config=project_root / (
            config.get("paths", "api_config", fallback=general.get("api_config", "")).strip()
            or "config/local/apis.ini"
        ),
        jobs=tuple(jobs),
        priority_cities=priority_names(config.get("report", "priority_cities", fallback="수도권"), regions),
        regions=regions,
        start=start,
        end=end,
        date_mode=mode,
        gmuc_max_pages=gmuc_max_pages,
        public_boards=public_boards,
        board_max_pages=max_pages,
        pdf_report=pdf_report,
    )
