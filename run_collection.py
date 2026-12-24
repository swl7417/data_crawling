from pathlib import Path
import sys


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    project_root = Path(__file__).resolve().parent
    sys.path.insert(0, str(project_root / "src"))
    from pdis.batch import main

    raise SystemExit(main(project_root))
