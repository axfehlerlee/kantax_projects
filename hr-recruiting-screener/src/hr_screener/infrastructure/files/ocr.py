import os
import shutil
import subprocess
import threading
from collections.abc import Callable
from io import BytesIO
from typing import Any

from hr_screener.application.ports import PdfExtractor
from hr_screener.infrastructure.files.pdf_reader import extract_pages

OCR_ENV = "HR_SCREENER_OCR"
TESSERACT_LANGUAGES = ("kor", "eng")
# 합성 한국어 스캔본 비교에서 300·200보다 150이 글자 일치율이 높았음
RENDER_DPI = 150
MAX_RENDER_PIXELS = 25_000_000
MAX_OCR_PAGES = 10
OCR_TIMEOUT_SECONDS = 60.0
# pypdfium2는 스레드 안전하지 않아 렌더링을 한 번에 하나씩 수행
_RENDER_LOCK = threading.Lock()


# OCR 실패: 렌더링 또는 글자 인식 실패 (해당 쪽은 판독 불가로 남김)
class OcrError(Exception):
    pass


# 쪽 이미지 생성: PDF의 한 쪽(0부터)을 PNG 바이트로 변환, 과대 크기는 축소
def render_page(content: bytes, index: int) -> bytes:
    import pypdfium2 as pdfium

    try:
        with _RENDER_LOCK:
            document = pdfium.PdfDocument(content)
            try:
                page = document[index]
                width, height = page.get_size()
                scale = RENDER_DPI / 72
                pixels = width * height * scale * scale
                if pixels > MAX_RENDER_PIXELS:
                    scale *= (MAX_RENDER_PIXELS / pixels) ** 0.5
                image = page.render(scale=scale).to_pil()
            finally:
                document.close()
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    except (pdfium.PdfiumError, ValueError, IndexError, OSError) as exc:
        raise OcrError(f"쪽 렌더링 실패: {type(exc).__name__}") from exc


# Tesseract 인식: 이미지를 표준 입력으로 전달해 글자를 읽음 (디스크에 저장하지 않음)
def tesseract_ocr(image: bytes) -> str:
    command = ["tesseract", "stdin", "stdout", "-l", "+".join(TESSERACT_LANGUAGES)]
    try:
        result = subprocess.run(
            command,
            input=image,
            capture_output=True,
            timeout=OCR_TIMEOUT_SECONDS,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise OcrError(f"OCR 실행 실패: {type(exc).__name__}") from exc
    return result.stdout.decode("utf-8", errors="replace")


# OCR 보강 추출기: 글자가 없는 쪽만 OCR로 읽고 status를 'ocr'로 구분
def with_ocr(
    base: PdfExtractor,
    ocr: Callable[[bytes], str],
    render: Callable[[bytes, int], bytes] = render_page,
    max_pages: int = MAX_OCR_PAGES,
) -> PdfExtractor:
    def extract(content: bytes) -> list[dict[str, Any]]:
        pages = base(content)
        empty = [p for p in pages if p["status"] == "empty"]
        for page in empty[:max_pages]:
            try:
                text = ocr(render(content, page["page"] - 1)).strip()
            except OcrError:
                continue
            if text:
                page["text"] = text
                page["status"] = "ocr"
        return pages

    return extract


# 설치 확인: tesseract 실행 파일, 언어 데이터, 선택 의존성을 서버 시작 시 점검
def check_tesseract_available() -> None:
    try:
        import PIL  # noqa: F401
        import pypdfium2  # noqa: F401
    except ImportError as exc:
        raise ValueError("OCR 의존성 없음: uv sync --extra ocr 실행 필요") from exc
    if shutil.which("tesseract") is None:
        raise ValueError("tesseract 실행 파일 없음: 설치 후 다시 시작")
    listed = subprocess.run(
        ["tesseract", "--list-langs"],
        capture_output=True,
        timeout=OCR_TIMEOUT_SECONDS,
        check=False,
    )
    installed = (listed.stdout + listed.stderr).decode("utf-8", errors="replace")
    missing = [lang for lang in TESSERACT_LANGUAGES if lang not in installed.split()]
    if missing:
        raise ValueError(f"tesseract 언어 데이터 없음: {', '.join(missing)}")


# PDF 추출기 선택: 환경 변수 HR_SCREENER_OCR로 off(기본)·tesseract 중 선택
def create_pdf_extractor() -> PdfExtractor:
    kind = (os.environ.get(OCR_ENV) or "off").strip().lower()
    if kind == "off":
        return extract_pages
    if kind == "tesseract":
        check_tesseract_available()
        return with_ocr(extract_pages, tesseract_ocr)
    raise ValueError(f"{OCR_ENV}는 off 또는 tesseract만 허용")
