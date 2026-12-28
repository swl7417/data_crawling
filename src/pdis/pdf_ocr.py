import json
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CANDIDATE = re.compile(r"접수|마감|보증금|임대료|월\s*세|자격|공급\s*대상|20\d{2}[.년/-]|\d{1,3}(?:,\d{3})+")
REVIEW_VERSION = 1


def scan_review(raw: bytes, digest: str, data_dir: Path) -> tuple[Path, list[dict]] | None:
    """Keep OCR output outside the notice database and report inputs."""
    try:
        import pymupdf
    except ImportError:
        raise ValueError("PDF 처리에는 PyMuPDF가 필요합니다 (python -m pip install PyMuPDF)") from None

    review = data_dir / "ocr_pending" / f"{digest}.json"
    if review.is_file():
        cached = json.loads(review.read_text(encoding="utf-8"))
        if cached.get("version") == REVIEW_VERSION and cached.get("sha256") == digest:
            return review, cached["pages"]
    try:
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            if document.needs_pass:
                raise ValueError("암호가 설정된 PDF입니다")
            if not len(document) or any(page.get_text().strip() for page in document):
                return None
            if sys.platform != "win32":
                raise ValueError("텍스트 레이어 없음 · 현재 환경에서 Windows 한국어 OCR을 사용할 수 없습니다")
            review.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix="ocr-", dir=review.parent.resolve()) as work:
                directory = Path(work)
                for page_number, page in enumerate(document, 1):
                    scale = min(240 / 72, 2450 / max(page.rect.width, page.rect.height))
                    pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB)
                    pixels.save(directory / f"page-{page_number:06d}.png")
                pages = windows_ocr(directory, len(document))
                pending = {"version": REVIEW_VERSION, "state": "review_pending", "sha256": digest,
                           "engine": "Windows.Media.Ocr", "language": "ko", "pages": pages}
                staged = directory / "pending.json"
                staged.write_text(json.dumps(pending, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                staged.replace(review)
    except pymupdf.FileDataError:
        raise ValueError("PDF 내부 형식을 읽을 수 없습니다") from None
    return review, pages


def windows_ocr(directory: Path, page_count: int) -> list[dict]:
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not powershell.is_file():
        raise ValueError("텍스트 레이어 없음 · Windows PowerShell을 찾을 수 없습니다")
    output = directory / "recognized.json"
    script = Path(__file__).with_name("pdf_ocr_windows.ps1")
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-File", str(script),
             "-ImageDirectory", str(directory.resolve()), "-Output", str(output.resolve())],
            capture_output=True, timeout=180, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("텍스트 레이어 없음 · OCR 처리 시간이 초과됐습니다") from None
    if result.returncode:
        reason = ("Windows 한국어 OCR을 사용할 수 없습니다" if b"PDIS_KOREAN_OCR_UNAVAILABLE" in result.stderr
                  else "Windows OCR 실행에 실패했습니다")
        raise ValueError(f"텍스트 레이어 없음 · {reason}")
    pages = json.loads(output.read_text(encoding="utf-8"))["pages"]
    if [page["pdf_page"] for page in pages] != list(range(1, page_count + 1)):
        raise ValueError("텍스트 레이어 없음 · OCR 결과와 원본 쪽수가 일치하지 않습니다")
    return pages


def print_scan_review(original: Path, review: Path, pages: list[dict], *, previously_approved: bool = False) -> None:
    status = "기존 승인 있음" if previously_approved else "확인 대기"
    print(f"  {status} | {original.name} | 텍스트 레이어 없음 · OCR 후보 (미확정)")
    for page in pages:
        lines = [" ".join(line["text"].split()) for line in page["lines"] if line["text"].strip()]
        candidates = [line for line in lines if CANDIDATE.search(line)][:4] or lines[:2]
        number = page["pdf_page"]
        print(f"    원문 {number}쪽 | {original.resolve().as_uri()}#page={number}")
        for line in candidates:
            print(f"      {line[:200]}")
        if not candidates:
            print("      OCR에서 확인한 문구 없음")
    print(f"    OCR 검토 파일 {review}")
