import copy
import hashlib
from typing import Any


# 내용 해시: 같은 문서인지 비교하는 SHA-256
def content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# 문서 추출 상태: 전체 ok, 일부 빈 페이지(partial), 텍스트 없음(needs_ocr)
def document_status(pages: list[dict[str, Any]]) -> str:
    if not pages or all(p["status"] == "empty" for p in pages):
        return "needs_ocr"
    if any(p["status"] == "empty" for p in pages):
        return "partial"
    return "ok"


# 근거 연결: 팩트의 인용문이 문서 어느 페이지에 있는지 찾아 evidence와 검증 여부 기록
def attach_evidence(
    facts: list[dict[str, Any]],
    pages: list[dict[str, Any]],
    file_id: str,
    doc_hash: str,
) -> list[dict[str, Any]]:
    result = []
    for fact in copy.deepcopy(facts):
        quote = (fact.get("quote") or "").strip()
        claimed = fact.get("source", {}).get("page")
        found = None
        if quote:
            # 기재한 페이지를 먼저 확인하고, 없으면 나머지 페이지에서 탐색
            ordered = sorted(pages, key=lambda p: p["page"] != claimed)
            found = next((p for p in ordered if quote in p["text"]), None)
        if found is not None:
            fact["verified"] = True
            fact["evidence"] = [
                {
                    "document_id": file_id,
                    "page": found["page"],
                    "quote": quote,
                    "content_hash": doc_hash,
                }
            ]
        else:
            fact["verified"] = False
            fact["evidence"] = []
        result.append(fact)
    return result
