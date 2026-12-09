from io import BytesIO
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from hr_screener.domain.errors import DocumentReadError


# 페이지별 텍스트 추출: 페이지 번호(1부터), 텍스트, 추출 상태(ok·empty) 반환
def extract_pages(content: bytes) -> list[dict[str, Any]]:
    try:
        reader = PdfReader(BytesIO(content))
        pages = []
        for number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            pages.append(
                {"page": number, "text": text, "status": "ok" if text else "empty"}
            )
        return pages
    except (PyPdfError, ValueError, OSError) as exc:
        raise DocumentReadError(f"PDF 읽기 실패: {type(exc).__name__}") from exc
