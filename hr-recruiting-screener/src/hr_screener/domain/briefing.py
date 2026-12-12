from typing import Any

# 서류 심사 의견 표시어: 내부 판정값을 채용 결정으로 읽히지 않는 문구로 변환 (저장값은 그대로 유지)
SCREENING_OPINION_LABELS = {
    "합격": "면접 진행 권고",
    "조건부합격": "조건 확인 후 면접 진행",
    "불합격": "대면 면접 대상 아님",
    "평가 미완료": "평가 미완료",
}
MAX_REASON_FACTS = 3
MAX_QUOTE_CHARS = 300  # Notion 블록 길이 제한을 넘지 않도록 원문 인용 상한


# 대면 면접 후보 여부: interview_eligible 기준, 키가 없는 이전 카드는 서류 심사 판정값으로 대체 (판정도 없으면 후보 아님)
def is_interview_candidate(card: dict[str, Any] | None) -> bool:
    if not card:
        return False
    eligible = card.get("interview_eligible")
    if eligible is None:
        eligible = (card.get("decision") or {}).get("final_decision") in (
            "합격",
            "조건부합격",
        )
    return eligible is True


# 서류 심사 의견 문구: 판정값이 없으면 평가 미완료로 표시
def screening_opinion_label(final_decision: str | None) -> str:
    if final_decision is None:
        return "평가 미완료"
    return SCREENING_OPINION_LABELS.get(final_decision, "확인 필요")


# 인용 줄임: 상한을 넘으면 앞부분만 남기고 말줄임표 추가
def _clip(text: str) -> str:
    return (
        text if len(text) <= MAX_QUOTE_CHARS else text[:MAX_QUOTE_CHARS].rstrip() + "…"
    )


# 원문 대조 완료 여부: 검증 표시(verified)가 True이고 문서 근거(evidence)에 인용문이 있는 사실만 해당
def _verified_evidence(fact: dict[str, Any]) -> dict[str, Any] | None:
    if fact.get("verified") is not True:
        return None
    evidence = fact.get("evidence") or []
    if not evidence or not (evidence[0].get("quote") or "").strip():
        return None
    if not evidence[0].get("document_id"):
        return None
    return evidence[0]


# 원문 대조 완료 여부 공개 함수: 화면·Notion·면접 질문이 같은 기준으로 확인 필요 사실을 가림
def is_source_verified(fact: dict[str, Any]) -> bool:
    return _verified_evidence(fact) is not None


# 만나는 이유: 원문 대조를 마친 사실만 최대 3건 (인용문·문서·쪽 포함)
def meeting_reasons(card: dict[str, Any]) -> list[dict[str, Any]]:
    reasons: list[dict[str, Any]] = []
    for fact in card.get("facts") or []:
        evidence = _verified_evidence(fact)
        if evidence is None:
            continue
        quote = evidence["quote"]
        document, page = evidence["document_id"], evidence.get("page")
        reasons.append(
            {
                "statement": fact["statement"],
                "quote": _clip(quote.strip()),
                "source_text": f"{document} {page}쪽" if page else str(document),
            }
        )
        if len(reasons) == MAX_REASON_FACTS:
            break
    return reasons


# OCR 안내 덧붙이기: OCR로 찾은 쪽이 있으면 원본에서 확인할 위치를 알려 줌
def _with_ocr_hint(fact: dict[str, Any]) -> str:
    hint = fact.get("ocr_hint")
    if not hint:
        return fact["statement"]
    return f"{fact['statement']} (OCR로 {hint['page']}쪽에서 찾음 · 원본 확인)"


# 원문 확인 필요 사실: 원문 대조를 마치지 못한 사실 (면접관 첫 화면에서 근거와 구분해 표시)
def unconfirmed_facts(card: dict[str, Any]) -> list[str]:
    return [
        _with_ocr_hint(f)
        for f in (card.get("facts") or [])
        if _verified_evidence(f) is None
    ][:MAX_REASON_FACTS]


# 사람이 확인할 조건: 평가자 조건(중복 제거)과 필수 확인·주의 특이사항을 한 목록으로 정리
# 평가 이견 메모는 이견을 낸 모든 평가자가 조건을 제시했고 반대가 없을 때만 제외 (조건 없는 우려는 이 메모에만 담김)
def open_checks(card: dict[str, Any]) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []
    proposers: dict[str, list[str]] = {}
    for review_key, label in (("tech_review", "실무"), ("hr_review", "HR")):
        for o in (card.get(review_key) or {}).get("opinions", []):
            if o.get("status") != "ok":
                continue
            for raw in o.get("conditions") or []:
                text = str(raw).strip()
                if text:
                    who = f"{label}/{o['participant']}"
                    names = proposers.setdefault(text, [])
                    if who not in names:
                        names.append(who)
    for text, names in proposers.items():
        checks.append(
            {
                "kind": "condition",
                "severity": "high",
                "title": text,
                "detail": "평가자 조건 · " + ", ".join(names),
            }
        )
    opinions = [
        o
        for key in ("tech_review", "hr_review")
        for o in (card.get(key) or {}).get("opinions", [])
        if o.get("status") == "ok"
    ]
    dissenters = [
        o for o in opinions if o.get("stance") != "approve" or o.get("conditions")
    ]
    covered_by_conditions = bool(dissenters) and all(
        o.get("stance") != "reject" and o.get("conditions") for o in dissenters
    )
    for note in card.get("special_notes") or []:
        if note.get("category") == "disagreement" and covered_by_conditions:
            continue
        if note.get("severity") in ("high", "medium"):
            checks.append(
                {
                    "kind": "note",
                    "severity": note["severity"],
                    "title": note["title"],
                    "detail": note["detail"],
                }
            )
    return checks
