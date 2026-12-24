import argparse
import json
import re
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from pdis.api_collection import replay_api, run_api
from pdis.collection import run_hug
from pdis.housing.sources import hug
from pdis.housing.sources.public_api import Query, SOURCES
from pdis.public_notices import WEB_SOURCES, replay_board
from pdis.storage.database import KST, get_run, open_database, report


def parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local housing data collection")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    import_command = commands.add_parser("import", help="bring a public CSV into the local database")
    import_command.add_argument("--source", choices=[hug.CODE], required=True)
    import_command.add_argument("--file", type=Path, required=True)
    collect_command = commands.add_parser("collect", help="collect a bounded window from an official API")
    collect_command.add_argument("--source", choices=SOURCES, required=True)
    collect_command.add_argument("--start", type=parse_day, required=True)
    collect_command.add_argument("--end", type=parse_day, required=True)
    collect_command.add_argument("--region", help="two-digit province code for LH, MyHome, or ApplyHome")
    collect_command.add_argument("--type", dest="housing_type", help="LH notice type code or iH section name")
    collect_command.add_argument("--page-size", type=int, default=10)
    collect_command.add_argument("--max-pages", type=int, default=10)
    collect_command.add_argument("--api-config", type=Path, help="API settings file (default: config/local/apis.ini)")
    replay_command = commands.add_parser("replay", help="parse the original bytes of a saved run")
    replay_command.add_argument("--run", type=int, required=True)
    report_command = commands.add_parser("report", help="show a day's runs and last complete import")
    report_command.add_argument("--date", type=parse_day, default=datetime.now(KST).date())
    args = parser.parse_args(argv)

    if args.command == "collect":
        if args.start > args.end:
            collect_command.error("--start must be on or before --end")
        if not 1 <= args.page_size <= 100 or args.max_pages < 1:
            collect_command.error("page size must be 1 to 100 and max pages must be positive")
        if args.region is not None and (
            args.source not in {"lh", "myhome", "applyhome"} or not re.fullmatch(r"[0-9]{2}", args.region)
            or (args.source == "applyhome" and args.region not in {"11", "41", "28"})
        ):
            collect_command.error("--region requires a two-digit LH/MyHome region or an ApplyHome capital-area code (11, 41, 28)")
        if args.housing_type is not None and (
            args.source not in {"lh", "ih"} or (args.source == "lh" and not re.fullmatch(r"[0-9]{2}", args.housing_type))
        ):
            collect_command.error("--type requires a two-digit LH code or an iH section name")

    try:
        with closing(open_database(args.data_dir)) as database:
            if args.command == "report":
                result = report(database, args.date)
            elif args.command == "import":
                result = run_hug(database, args.data_dir, source_file=args.file)
            elif args.command == "collect":
                query = Query(args.start, args.end, args.region, args.housing_type, args.page_size, args.max_pages)
                result = run_api(database, args.data_dir, SOURCES[args.source], query, api_config=args.api_config)
            else:
                original = get_run(database, args.run)
                if original is not None and original["mode"] == "collect":
                    if original["source_code"] in WEB_SOURCES:
                        result = replay_board(database, args.data_dir, original)
                    else:
                        result = replay_api(database, args.data_dir, original)
                else:
                    result = run_hug(database, args.data_dir, replay_id=args.run)
    except ValueError as error:
        print(f"pdis: {error}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error) as error:
        print(f"pdis: local storage unavailable ({type(error).__name__})", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130

    print(json.dumps(result, indent=2))
    if result.get("status") == "partial":
        return 2
    return 1 if result.get("status") == "failed" else 0
