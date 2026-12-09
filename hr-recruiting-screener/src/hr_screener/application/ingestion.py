import copy
from typing import Any

from hr_screener.application.ports import DocumentSource, PdfExtractor
from hr_screener.domain.evidence import attach_evidence, content_hash, document_status


# 지원자 입력 구성: 지원서 정보와 문서를 합쳐 근거가 연결된 팩트와 문서 정보(document)를 가진 입력 반환
def ingest_candidate(
    application: dict[str, Any],
    source: DocumentSource,
    file_ref: str,
    extract_pages: PdfExtractor,
) -> dict[str, Any]:
    fetched = source.fetch(file_ref)
    pages = extract_pages(fetched["content"])
    doc_hash = content_hash(fetched["content"])
    status = document_status(pages)

    candidate = copy.deepcopy(application)
    candidate["resume_facts"] = attach_evidence(
        application.get("resume_facts", []), pages, fetched["file_id"], doc_hash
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
