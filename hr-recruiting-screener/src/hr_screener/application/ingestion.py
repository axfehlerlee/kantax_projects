import copy
from typing import Any

from hr_screener.application.ports import DocumentSource, PdfExtractor
from hr_screener.domain.evidence import attach_evidence, content_hash, document_status
from hr_screener.domain.resume import extract_resume_facts


# 지원자 입력 구성: 지원서 정보와 문서를 합쳐 근거가 연결된 팩트와 문서 정보(document)를 가진 입력 반환
def ingest_candidate(
    application: dict[str, Any],
    source: DocumentSource,
    file_ref: str,
    extract_pages: PdfExtractor,
) -> dict[str, Any]:
    fetched = source.fetch(file_ref)
    return ingest_document(application, fetched, extract_pages)


# 수집 완료 문서 처리: 동일 바이트의 추출·해시·근거 대조 및 누락 팩트 생성
def ingest_document(
    application: dict[str, Any],
    fetched: dict[str, Any],
    extract_pages: PdfExtractor,
) -> dict[str, Any]:
    pages = extract_pages(fetched["content"])
    doc_hash = content_hash(fetched["content"])
    status = document_status(pages)

    candidate = copy.deepcopy(application)
    facts = application.get("resume_facts")
    if facts is None:
        facts = extract_resume_facts(pages, fetched["name"])
    candidate["resume_facts"] = attach_evidence(
        facts, pages, fetched["file_id"], doc_hash
    )
    candidate["document"] = {
        "file_id": fetched["file_id"],
        "name": fetched["name"],
        "modified": fetched["modified"],
        "content_hash": doc_hash,
        "page_count": len(pages),
        "status": status,
    }
    return candidate
