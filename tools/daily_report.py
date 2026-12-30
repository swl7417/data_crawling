"""예약 실행용. 평소 수집 명령을 그대로 실행하고 화면 출력을 data/logs에 남깁니다."""
import sys
import traceback
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run(project_root: Path, command) -> int:
    folder = project_root / "data" / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    with (folder / f"{now:%Y-%m-%d}.log").open("a", encoding="utf-8", buffering=1) as log:
        # pythonw has no console, so prints need a real stream.
        streams = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = log
        try:
            print(f"\n===== {now:%H:%M:%S} 시작")
            code = command(project_root, [])
        except Exception:
            traceback.print_exc()
            code = 1
        finally:
            sys.stdout, sys.stderr = streams
        print(f"===== {datetime.now():%H:%M:%S} 종료 코드 {code}", file=log)
    return code


if __name__ == "__main__":
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from pdis.batch import main

    raise SystemExit(run(PROJECT_ROOT, main))
