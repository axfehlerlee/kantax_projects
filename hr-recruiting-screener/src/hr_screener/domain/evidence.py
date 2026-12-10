import copy
import difflib
import hashlib
import re
from typing import Any


# 내용 해시: 같은 문서인지 비교하는 SHA-256
def content_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# 문서 추출 상태: 전체 ok, 일부 빈 페이지(partial), 텍스트 없음(needs_ocr), OCR로 읽음(ocr)
def document_status(pages: list[dict[str, Any]]) -> str:
    if not pages or all(p["status"] == "empty" for p in pages):
        return "needs_ocr"
    if any(p["status"] == "empty" for p in pages):
        return "partial"
    if any(p["status"] == "ocr" for p in pages):
        return "ocr"
    return "ok"


# 공백 제거: OCR이 글자 사이 공백을 다르게 읽어도 같은 문장으로 비교
def _compact(text: str) -> str:
    return "".join(text.split())


# OCR 오타 허용 기준: 관련 없는 문장은 걸리지 않도록 높게 잡고, 짧은 인용문은 완전 일치만 인정
OCR_HINT_SIMILARITY = 0.8
OCR_FUZZY_MIN_CHARS = 8


# 뜻을 뒤집는 표지: 한쪽에만 있으면 비슷해 보여도 다른 문장으로 봄
NEGATIONS = ("없", "않", "못", "아니")


# 뜻 보존 확인: 숫자가 같고, 부정 표현이 인용문과 어긋나지 않아야 함 (뒤이어 붙는 부정도 확인)
def _same_meaning(needle: str, window: str, around: str) -> bool:
    if re.findall(r"\d+", needle) != re.findall(r"\d+", window):
        return False
    return all(
        mark in window if mark in needle else mark not in around for mark in NEGATIONS
    )


# OCR 위치 후보 판정: 공백을 뺀 인용문이 그대로 있거나 몇 글자만 다른 구간이 있는지 확인
def _appears_in_ocr(quote: str, text: str) -> bool:
    needle, haystack = _compact(quote), _compact(text)
    if needle in haystack:
        return True
    if len(needle) < OCR_FUZZY_MIN_CHARS:
        return False
    matcher = difflib.SequenceMatcher(autojunk=False)
    matcher.set_seq2(needle)
    for start in range(max(1, len(haystack) - len(needle) + 1)):
        matcher.set_seq1(haystack[start : start + len(needle)])
        if (
            matcher.quick_ratio() >= OCR_HINT_SIMILARITY
            and matcher.ratio() >= OCR_HINT_SIMILARITY
            and _same_meaning(
                needle,
                haystack[start : start + len(needle)],
                haystack[start : start + len(needle) + 4],
            )
        ):
            return True
    return False


# 근거 연결: 팩트의 인용문이 문서 어느 페이지에 있는지 찾아 evidence와 검증 여부 기록
# OCR로 읽은 쪽에서만 찾으면 검증으로 인정하지 않고 확인할 쪽(ocr_hint)만 남김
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
            found = next(
                (p for p in ordered if p.get("status") != "ocr" and quote in p["text"]),
                None,
            )
        fact.pop("ocr_hint", None)
        if quote and found is None:
            ocr_pages = [
                p
                for p in sorted(pages, key=lambda p: p["page"] != claimed)
                if p.get("status") == "ocr"
            ]
            # 그대로 있는 쪽을 먼저 찾고, 없을 때만 비슷한 구간을 찾음
            hint = next(
                (p for p in ocr_pages if _compact(quote) in _compact(p["text"])), None
            ) or next(
                (p for p in ocr_pages if _appears_in_ocr(quote, p["text"])), None
            )
            if hint is not None:
                fact["ocr_hint"] = {"document_id": file_id, "page": hint["page"]}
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
