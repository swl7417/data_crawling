import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from pdis.api_collection import run_api
from pdis.api_config import MissingApiKey
from pdis.attachment_archive import AttachmentContext, archive_pdf, context_for_notice
from pdis.collection_settings import REGION_CODES, REGION_NAMES, CollectionSettings, load_settings
from pdis.daily_summary import SummaryNotice, is_housing_notice, row_regions, write_daily_summary, write_report_file
from pdis.gmuc_pdf import collect_gmuc
from pdis.housing.cost_comparison import compare_sample, load_market_sample
from pdis.housing.manual_listings import cancel_listing, import_listings, list_listings, restore_listing
from pdis.housing.notice_identity import notice_key
from pdis.housing.sources.public_api import ODCLOUD_SOURCES, Query, SOURCES
from pdis.commentary import build_report_context, commentary_paths, load_commentary
from pdis.llm_context import build_context
from pdis.llm_response import check_response
from pdis.pdf_inbox import pending_paths, process_inbox, title_key
from pdis.pdf_report import write_pdf_report
from pdis.public_notices import BOARD_BY_NAME, collect_board, collect_gh_attachment, myhome_matches
from pdis.public_pdf import PublicWebSession, download_pdf
from pdis.sh_schedule import collect_sh_schedules
from pdis.storage.database import KST, open_database
from pdis.summary_query import latest_summary, query_summary

SOURCE_NAMES = {
    "lh": "LH", "myhome": "마이홈", "ih": "iH", "applyhome": "청약홈 공공지원 민간임대",
    "hug_api": "HUG 든든전세 공개 스냅샷", "sh_api": "SH 공고홍보 공개 스냅샷",
}
STATUSES = {"success": "성공", "empty": "정상 0건", "partial": "부분 수집", "failed": "실패"}


def query_label(code: str, query: Query) -> str:
    if code == "hug_api":
        return SOURCE_NAMES[code]
    if code == "applyhome":
        regions = ", ".join(REGION_NAMES.get(region, region) for region in query.regions)
        return f"{SOURCE_NAMES[code]} / {regions}"
    region = "인천" if code == "ih" else REGION_NAMES.get(query.region, query.region)
    label = f"{SOURCE_NAMES[code]} / {region}"
    return f"{label} / {query.housing_type}" if query.housing_type else label


def query_window(code: str, query: Query) -> str:
    if code == "myhome":
        return f"{query.start:%Y-%m} ~ {query.end:%Y-%m} (월 단위)"
    if code == "hug_api":
        return "공개분 전체"
    if code == "sh_api":
        return f"공개분 내 {query.start} ~ {query.end}"
    return f"{query.start} ~ {query.end}"


def print_scope(settings: CollectionSettings) -> None:
    regions = ", ".join(REGION_NAMES.get(code, code) for code in settings.regions)
    days = (settings.end - settings.start).days + 1
    period = f"최근 {days}일" if settings.date_mode == "rolling" else f"고정 {days}일"
    priority = " → ".join(f"{rank}. {city}" for rank, city in enumerate(settings.priority_cities, start=1))
    print(f"검색 지역  {regions}")
    print(f"조회 기간  {settings.start} ~ {settings.end} ({period}, KST)")
    print(f"우선 표시  {priority or '없음'}\n")


def print_priority(
    database: sqlite3.Connection,
    completed: list[tuple[int, Query]],
    cities: tuple[str, ...],
    today: date,
) -> None:
    if not cities:
        return
    print("\n우선 지역 공고 후보")
    grouped = defaultdict(list)
    for run_id, query in completed:
        records = database.execute(
            """
            SELECT n.source_code, n.external_id, v.content_json
            FROM notice_observation AS o
            JOIN notice_version AS v ON v.id = o.notice_version_id
            JOIN notice AS n ON n.id = v.notice_id
            WHERE o.run_id = ?
            ORDER BY o.page_number, o.record_number
            """,
            (run_id,),
        )
        for source, external_id, body in records:
            fields = json.loads(body)
            posted = fields.get("announced_date")
            if posted and not query.start.isoformat() <= posted <= query.end.isoformat():
                continue
            grouped[notice_key(source, external_id, fields)].append((source, fields))

    matches = []
    for (source, _), records in grouped.items():
        # iH posts land sales, bids and results on the same board.
        if not is_housing_notice(SummaryNotice(source, [row for _, row in records])):
            continue
        address = " ".join(row.get(key) or "" for _, row in records for key in ("district", "address"))
        name = " ".join(row.get(key) or "" for _, row in records for key in ("title", "complex"))
        ranked = [(SOURCE_NAMES[source], row) for source, row in sorted(records, key=lambda item: item[0] != "lh")]
        first = ranked[0][1]
        regions = set().union(*(row_regions(row) or ({"28"} if source == "ih" else set()) for source, row in records))
        deadline = next((row["application_end_date"] for _, row in ranked if row.get("application_end_date")), None)
        sources = ", ".join(dict.fromkeys(source for source, _ in ranked))
        for index, city in enumerate(cities):
            if city in REGION_CODES:
                evidence = "시·도" if REGION_CODES[city] in regions else None
            else:
                evidence = "주소·시군구" if city in address else "공고·단지명" if city in name else None
            if evidence:
                if deadline is None:
                    period = 1
                else:
                    period = 2 if deadline < today.isoformat() else 0
                matches.append((
                    index, period, deadline or "", first["title"],
                    evidence, sources, first.get("url") or "",
                ))
    if not matches:
        print("  이번에 확인된 공고에서 지정 지역과 일치하는 항목이 없습니다.")
    for index, _, deadline, title, evidence, sources, url in sorted(matches):
        print(f"  {cities[index]} | {title} | 마감 {deadline or '미확인'} | {sources} | {evidence}")
        if url:
            print(f"    {url}")


def collect(settings: CollectionSettings, today: date) -> int:
    statuses = []
    completed = []
    with closing(open_database(settings.data_dir)) as database:
        for code, query in settings.jobs:
            label = query_label(code, query)
            print(f"조회 중  {label}  {query_window(code, query)}", flush=True)
            try:
                result = run_api(database, settings.data_dir, SOURCES[code], query, api_config=settings.api_config)
            except (ValueError, OSError, sqlite3.Error) as error:
                detail = str(error) if isinstance(error, ValueError) else type(error).__name__
                statuses.append("failed")
                label = "인증 대기" if code in ODCLOUD_SOURCES and isinstance(error, MissingApiKey) else "실패"
                print(f"  {label} | {detail}")
                continue
            status = result["status"]
            statuses.append(status)
            if status in ("success", "empty"):
                completed.append((result["id"], query))
                detail = (
                    f"신규 {result['new_count']} · 변경 {result['changed_count']} · "
                    f"기존 {result['unchanged_count']}행"
                )
            else:
                detail = result["error"] or ""
            if code == "hug_api" and result["snapshot_id"] is not None:
                detail = f"공개분 {result['accepted_rows']}행 · 확인 필요 {result['rejected_rows']}행"
            print(f"  {STATUSES[status]} | 실행 {result['id']} | {detail}")

        failed = len(statuses) - len(completed)
        print(f"\n조회 {len(statuses)}건 | 정상 {len(completed)}건(0건 조회 포함) | 부분·실패 {failed}건")
        print(f"저장 위치  {settings.data_dir / 'pdis.sqlite3'}")
        print_priority(database, completed, settings.priority_cities, today)

    if len(completed) == len(statuses):
        return 0
    return 2 if completed or "partial" in statuses else 1


def collect_pdf(args, settings: CollectionSettings, project_root: Path) -> int:
    with closing(open_database(settings.data_dir)) as database:
        city = args.city or "시군구 미확인"
        if args.notice_id:
            context = context_for_notice(database, args.source or "lh", args.notice_id, city)
        if args.web_pdf:
            download = download_pdf(args.web_pdf)
            filename, content, file_url = download.filename, download.content, download.file_url
        else:
            path = project_root / args.pdf
            filename, content, file_url = path.name, path.read_bytes(), None
        if args.notice_id:
            context = replace(context, file_url=file_url)
        else:
            context = AttachmentContext(
                args.source or "manual", args.title or Path(filename).stem, args.region or "지역 미확인",
                city, args.posted, args.web_pdf, file_url,
            )
        result = archive_pdf(database, settings.data_dir, context, filename, content)
    print(f"원본 PDF  {result['original']}")
    print(f"검토 요약  {result['summary']}")
    print(
        f"{result['pages']}쪽 | 면적 {result['areas']}행 | 임대조건 {result['rent_terms']}행 | "
        f"접수 기간 {result['application_windows']}건"
    )
    if result["reused"]:
        print("같은 내용의 원본을 재사용했습니다.")
    return 0


def import_inbox(settings: CollectionSettings, *, show_empty: bool = True, interactive: bool = False) -> int:
    if not show_empty and not pending_paths(settings.inbox_dir):
        return 0
    with closing(open_database(settings.data_dir)) as database:
        return process_inbox(
            database, settings.data_dir, settings.inbox_dir, settings.priority_cities, interactive=interactive,
        )


def collect_public_boards(settings: CollectionSettings, problems: list[str]) -> int:
    session = PublicWebSession()
    status = 0
    with closing(open_database(settings.data_dir)) as database:
        for name in settings.public_boards:
            board = BOARD_BY_NAME[name]
            print(f"\n조회 중  {name}  {settings.start} ~ {settings.end}", flush=True)
            run, records = collect_board(
                database, settings.data_dir, board, settings.start, settings.end, settings.board_max_pages, session,
            )
            if run["status"] not in ("success", "empty"):
                print(f"  {STATUSES[run['status']]} | 실행 {run['id']} | {run['error']}")
                status = 2
                continue
            keys, titles = myhome_matches(database, board)
            missing = [
                record for record in records if record.external_id not in keys
                and (title_key(record.fields["title"]), record.fields["announced_date"]) not in titles
            ]
            print(
                f"  {STATUSES[run['status']]} | 실행 {run['id']} | 모집 {len(records)}건 · "
                f"마이홈 미확인 {len(missing)}건"
            )
            for record in missing:
                fields = record.fields
                print(f"    {fields['announced_date']} | {fields['title']}\n    {fields['url']}")
            if board.section and missing:
                pdf_status = Counter()
                for record in missing:
                    try:
                        pdf_status[collect_gh_attachment(database, settings.data_dir, record, session)] += 1
                    except (ValueError, OSError, sqlite3.Error, RuntimeError) as error:
                        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
                        print(f"    PDF 확인 대기 | {record.fields['title']} | {detail}")
                        pdf_status["확인 대기"] += 1
                print("  GH PDF | " + " · ".join(f"{name} {pdf_status[name]}건" for name in ("보관", "기존", "확인 대기")))
            elif missing:
                results, failed = collect_sh_schedules(
                    database, settings.data_dir, run["id"], missing, session, datetime.now(KST).date(),
                )
                for title, result in results:
                    print(f"    접수 일정 | {title} | {result}")
                print(f"  SH 접수 일정 | 조회 {len(results)}건 · 실패 {len(failed)}건")
                if failed:
                    problems.append(f"SH 접수 일정 {len(failed)}건")
                    status = 2
    return status


def write_reports(settings: CollectionSettings, problems: list[str]) -> int:
    now = datetime.now(KST)
    with closing(open_database(settings.data_dir)) as database:
        path = write_daily_summary(database, settings, now)
        print(f"공고 일일 요약  {path}")
        if settings.pdf_report:
            try:
                commentary, issue = load_commentary(path.with_suffix(".json"))
                if issue:
                    print(f"해설 제외  {issue}")
                path = write_pdf_report(database, path.with_suffix(".json"), now, problems, commentary, issue)
            except (ValueError, OSError) as error:
                # The summary is already saved, so only the PDF is missing.
                print(f"PDF 리포트 실패 | {error if isinstance(error, ValueError) else type(error).__name__}")
                return 2
            print(f"PDF 데일리 리포트  {path}")
    return 0


def main(project_root: Path, argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="설정 파일을 읽어 공공임대 공고를 수집합니다")
    parser.add_argument("--config", type=Path, default=Path("config/collection.ini"))
    parser.add_argument("--dry-run", action="store_true", help="실제 조회 없이 설정과 실행 범위를 표시합니다")
    documents = parser.add_mutually_exclusive_group()
    documents.add_argument("--pdf", type=Path, help="직접 받은 PDF를 로컬 보관하고 추출합니다")
    documents.add_argument("--web-pdf", help="허용된 공식 게시글 또는 PDF URL에서 가져옵니다")
    documents.add_argument("--inbox", action="store_true", help="inbox의 PDF만 처리하고 확인 대기 파일을 등록합니다")
    documents.add_argument("--report", action="store_true", help="저장된 자료로 우선 지역 공고 일일 요약만 작성합니다")
    documents.add_argument("--report-context", action="store_true",
                           help="최신 요약의 마감 전 공고로 리포트 해설용 LLM 입력 JSON을 저장합니다")
    documents.add_argument("--query", nargs=2, metavar=("지역", "신청유형"), help="저장된 요약 JSON에서 공급유형을 조회합니다")
    documents.add_argument("--llm-context", nargs=2, metavar=("지역", "신청유형"),
                           help="저장된 요약에서 인용 ID가 붙은 오프라인 LLM 입력 JSON을 만듭니다")
    documents.add_argument("--check-llm-response", nargs=2, type=Path, metavar=("입력JSON", "응답JSON"),
                           help="모델 응답의 인용·공급유형·미확인 상태·숫자를 LLM 입력과 대조합니다")
    documents.add_argument("--compare-costs", type=Path, metavar="표본목록",
                           help="국토부 전월세와 K-apt 관리비 표본을 오프라인으로 비교합니다")
    documents.add_argument("--import-listings", type=Path, metavar="매물CSV",
                           help="부천·광명 수기 매물 CSV를 로컬 저장소에 등록합니다")
    documents.add_argument("--cancel-listing", nargs=2, metavar=("매물ID", "확인일"),
                           help="잘못 등록한 확인일의 매물 기록을 조회에서 제외합니다")
    documents.add_argument("--restore-listing", nargs=2, metavar=("매물ID", "확인일"),
                           help="취소한 매물 기록을 다시 조회되게 합니다")
    documents.add_argument("--listings", action="store_true", help="로컬 수기 매물을 조회합니다")
    parser.add_argument("--listing-city", choices=("부천", "부천시", "광명", "광명시"), help="매물 조회 지역")
    parser.add_argument("--market-sample", type=Path, metavar="표본목록", help="매물 조회에 연결할 검증 자료")
    parser.add_argument("--rank", type=int, metavar="순위", help="요약 조회의 신청 순위")
    parser.add_argument("--from", dest="query_start", type=date.fromisoformat, metavar="YYYY-MM-DD", help="요약 조회 접수 기간 시작일")
    parser.add_argument("--to", dest="query_end", type=date.fromisoformat, metavar="YYYY-MM-DD", help="요약 조회 접수 기간 종료일")
    parser.add_argument("--summary", type=Path, help="조회할 일일 요약 JSON 경로 (기본값은 최신 요약)")
    parser.add_argument("--notice-id", help="PDF를 연결할 로컬 공고의 원문 ID")
    parser.add_argument("--source", choices=("lh", "myhome", "ih", "gh", "hug", "gmuc"), help="PDF 공고 기관")
    parser.add_argument("--city", help="PDF를 분류할 시·군·구")
    parser.add_argument("--region", help="독립 PDF의 시·도")
    parser.add_argument("--posted", type=date.fromisoformat, help="독립 PDF의 게시일 (YYYY-MM-DD)")
    parser.add_argument("--title", help="독립 PDF의 공고명")
    args = parser.parse_args(argv)
    pdf_mode = args.pdf or args.web_pdf
    if not pdf_mode and any((args.notice_id, args.source, args.city, args.region, args.posted, args.title)):
        parser.error("PDF 설정에는 --pdf 또는 --web-pdf가 필요합니다")
    summary_query = args.query or args.llm_context
    if not summary_query and any(value is not None for value in (args.rank, args.query_start, args.query_end, args.summary)):
        parser.error("요약 조회 옵션에는 --query 또는 --llm-context가 필요합니다")
    if summary_query and (args.dry_run or (args.rank is not None and args.rank < 1)):
        parser.error("요약 조회는 --dry-run과 함께 사용할 수 없으며 순위는 1 이상이어야 합니다")
    if not args.listings and (args.listing_city or args.market_sample):
        parser.error("--listing-city 및 --market-sample은 --listings와 함께 사용하세요")
    listing_mode = args.import_listings or args.listings or args.cancel_listing or args.restore_listing
    if listing_mode and args.dry_run:
        parser.error("수기 매물 등록과 조회에는 --dry-run을 사용할 수 없습니다")
    if args.check_llm_response and args.dry_run:
        parser.error("--check-llm-response와 --dry-run은 함께 사용할 수 없습니다")
    today = datetime.now(KST).date()
    try:
        if args.check_llm_response:
            result = check_response(*(project_root / path for path in args.check_llm_response))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["status"] == "accepted" else 1
        if summary_query:
            path = args.summary
            if path is None:
                settings = load_settings(project_root / args.config, project_root, today)
                path = latest_summary(settings.data_dir / "reports")
            result = query_summary(project_root / path, *summary_query, args.rank, args.query_start, args.query_end)
            if args.llm_context:
                result = build_context(result)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        settings = load_settings(project_root / args.config, project_root, today)
        if listing_mode:
            market = (load_market_sample(settings.data_dir, project_root / args.market_sample, require_sale_scope=True)
                      if args.market_sample else None)
            city = f"{args.listing_city.removesuffix('시')}시" if args.listing_city else ""
            with closing(open_database(settings.data_dir)) as database:
                if args.import_listings:
                    result = import_listings(database, settings.data_dir, project_root / args.import_listings, today)
                elif args.cancel_listing:
                    result = cancel_listing(database, *args.cancel_listing)
                elif args.restore_listing:
                    result = restore_listing(database, *args.restore_listing)
                else:
                    result = list_listings(database, settings.data_dir, city, market)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.report_context:
            if args.dry_run:
                parser.error("--report-context와 --dry-run은 함께 사용할 수 없습니다")
            summary = latest_summary(settings.data_dir / "reports")
            context = build_report_context(json.loads(summary.read_text(encoding="utf-8")))
            output, answer = commentary_paths(summary)
            write_report_file(output, json.dumps(context, ensure_ascii=False, indent=2) + "\n")
            print(f"해설 입력  {output}\n해설 응답을 저장할 곳  {answer}")
            return 0
        if args.compare_costs:
            if args.dry_run:
                parser.error("--compare-costs와 --dry-run은 함께 사용할 수 없습니다")
            with closing(open_database(settings.data_dir)) as database:
                path = compare_sample(database, settings.data_dir, project_root / args.compare_costs)
            print(f"주거비 표본 비교  {path}")
            return 0
        if args.report:
            if args.dry_run:
                parser.error("--report와 --dry-run은 함께 사용할 수 없습니다")
            return write_reports(settings, [])
        if pdf_mode:
            if args.dry_run:
                parser.error("--dry-run은 공고 목록 조회에 사용합니다")
            return collect_pdf(args, settings, project_root)
        if args.inbox and not args.dry_run:
            return import_inbox(settings, interactive=sys.stdin.isatty())
        if args.dry_run:
            print(f"PDF 가져오기 폴더  {settings.inbox_dir}")
            print(f"폴더의 PDF  {len(pending_paths(settings.inbox_dir))}건\n")
            if args.inbox:
                return 0
        print_scope(settings)
        if args.dry_run:
            for code, query in settings.jobs:
                print(f"{query_label(code, query)}  {query_window(code, query)}")
            if settings.gmuc_max_pages:
                print(f"광명도시공사 / 경기지방중소벤처기업청 재게시 PDF  {settings.start} ~ {settings.end}")
            for name in settings.public_boards:
                print(f"{name} / 공개 목록  {settings.start} ~ {settings.end}")
            print(f"총 {len(settings.jobs) + bool(settings.gmuc_max_pages) + len(settings.public_boards)}개 조회")
            return 0
        collection_status = collect(settings, today) if settings.jobs else 0
        gmuc_status = 0
        if settings.gmuc_max_pages:
            with closing(open_database(settings.data_dir)) as database:
                gmuc_status = collect_gmuc(database, settings.data_dir, settings.start, settings.end, settings.gmuc_max_pages)
        problems = []
        board_status = collect_public_boards(settings, problems) if settings.public_boards else 0
        inbox_status = import_inbox(settings, show_empty=False)
        problems += [label for status, label in ((gmuc_status, "광명도시공사"), (inbox_status, "inbox PDF")) if status]
        report_status = write_reports(settings, problems)
        return max(collection_status, gmuc_status, board_status, inbox_status, report_status)
    except KeyboardInterrupt:
        print("\n수집을 중단했습니다.", file=sys.stderr)
        return 130
    except ValueError as error:
        if args.compare_costs:
            label = "주거비 비교 오류"
        elif listing_mode:
            label = "수기 매물 처리 오류"
        else:
            label = "PDF 처리 오류" if pdf_mode else "요약 조회 오류" if args.query else "설정 오류"
        print(f"{label} | {error}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error) as error:
        if args.query:
            print(f"요약 조회 오류 | {getattr(error, 'filename', None) or type(error).__name__}", file=sys.stderr)
            return 1
        print(f"로컬 저장소 오류 | {type(error).__name__}", file=sys.stderr)
        return 1
