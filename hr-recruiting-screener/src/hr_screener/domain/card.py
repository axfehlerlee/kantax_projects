import copy
from typing import Any

from hr_screener.domain.review import validate_interview_questions
from hr_screener.domain.state import CandidateScreeningState

SEVERITY_ORDER = {"high": 0, "medium": 1, "info": 2}


# 다수결 집계: 실무·HR 최신 의견의 찬성·조건부·반대·실패 표 수 계산
def summarize_votes(
    tech_opinions: list[dict[str, Any]], hr_opinions: list[dict[str, Any]]
) -> dict[str, dict[str, int]]:
    def _count(opinions: list[dict[str, Any]]) -> dict[str, int]:
        counts = {"approve": 0, "conditional": 0, "reject": 0, "failed": 0}
        for o in opinions:
            stance = o.get("stance")
            if o.get("status") != "ok" or stance not in (
                "approve",
                "conditional",
                "reject",
            ):
                counts["failed"] += 1
            else:
                counts[stance] += 1
        return counts

    return {
        "tech": _count(tech_opinions),
        "hr": _count(hr_opinions),
        "total": _count(tech_opinions + hr_opinions),
    }


# 점수 요약: 유효 의견 중 1~5점 점수가 있는 경우 부서별 평균 계산 (없으면 None)
def summarize_scores(
    tech_opinions: list[dict[str, Any]], hr_opinions: list[dict[str, Any]]
) -> dict[str, float | None]:
    def _avg(opinions: list[dict[str, Any]]) -> float | None:
        scores = [
            o["score"]
            for o in opinions
            if o.get("status") == "ok"
            and isinstance(o.get("score"), int)
            and not isinstance(o.get("score"), bool)
        ]
        if not scores:
            return None
        return round(sum(scores) / len(scores), 1)

    return {"tech_avg": _avg(tech_opinions), "hr_avg": _avg(hr_opinions)}


# 특이사항 수집: 대면 면접관 브리핑용 배경·경고 메모를 자동 규칙과 에이전트 의견에서 조립
def collect_special_notes(state: CandidateScreeningState) -> list[dict[str, str]]:
    notes: list[dict[str, str]] = []

    def add(category: str, severity: str, source: str, title: str, detail: str) -> None:
        notes.append(
            {
                "category": category,
                "severity": severity,
                "source": source,
                "title": title,
                "detail": detail,
            }
        )

    facts = state["resume_facts"]
    salary_check = facts["salary_check"]
    opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]
    valid = [o for o in opinions if o.get("status") == "ok"]
    failed = [
        f"{o['role']}/{o['participant']}" for o in opinions if o.get("status") != "ok"
    ]

    # 1) 처우 특이사항: 부합이 아닌 모든 상태(초과·입력 부족·재조회)
    salary_status = salary_check["status"]
    if salary_status != "부합":
        expected = facts.get("expected_salary")
        cap = salary_check.get("cap")
        if salary_status == "초과" and expected is not None and cap is not None:
            diff = expected - cap
            add(
                "salary",
                "high",
                "salary_check",
                "희망 연봉이 사내 밴드 상한 초과",
                f"희망 연봉 {expected:,}원 / 상한 {cap:,}원 (+{diff:,}원)",
            )
        else:
            add(
                "salary",
                "high",
                "salary_check",
                f"처우 확인 필요: {salary_status}",
                f"처우 조회 상태가 '{salary_status}'로 기록됨",
            )

    # 2) 문서 판독 불가: 이미지형 PDF 등
    doc = facts.get("document") or {}
    if doc.get("status") == "needs_ocr":
        doc_name = doc.get("name") or doc.get("file_id") or "원본 문서"
        add(
            "document",
            "high",
            "document",
            "텍스트 판독 불가 문서(OCR 필요)",
            f"{doc_name}에서 텍스트를 추출하지 못해 원문 직접 확인 필요",
        )

    if doc.get("status") == "ocr":
        add(
            "document",
            "medium",
            "document",
            "OCR로 읽은 문서",
            "글자 인식 결과는 틀릴 수 있어 근거로 인정하지 않음. 원본 확인 필요",
        )

    # 3) 원문 근거 미확인 팩트
    unverified = [
        f["statement"] for f in facts["facts"] if f.get("verified", True) is False
    ]
    if unverified:
        add(
            "evidence",
            "medium",
            "resume_facts",
            f"원문 근거 미확인 사실 {len(unverified)}건",
            " / ".join(unverified),
        )

    # 4) 평가 이견·조건부 의견 또는 합의 미도달
    dissent = [
        f"{o['role']}/{o['participant']} {o['stance']}: {o['reason']}"
        for o in valid
        if o["stance"] != "approve" or o.get("conditions")
    ]
    if dissent:
        add(
            "disagreement",
            "medium",
            "reconciliation",
            "평가 이견 · 조건부 의견 존재",
            " / ".join(dissent),
        )
    elif not state["is_consensus"]:
        add(
            "disagreement",
            "medium",
            "reconciliation",
            "평가 합의 미도달",
            f"조정 {state['reconciliation_attempts']}회 후 합의 미도달 상태로 위원장 확정",
        )

    # 5) 에이전트 호출 실패
    if failed:
        add(
            "system",
            "medium",
            "agents",
            f"평가자 호출 실패 {len(failed)}건",
            "집계 제외: " + ", ".join(failed),
        )

    # 6) 에이전트 개별 특이사항 메모 (중복 제거)
    seen: set[str] = set()
    for o in valid:
        for raw in o.get("special_notes") or []:
            if not isinstance(raw, str):
                continue
            text = raw.strip()
            if text and text not in seen:
                seen.add(text)
                role_label = "실무" if o["role"] == "tech" else "HR"
                add(
                    o["role"],
                    "info",
                    f"{o['role']}/{o['participant']}",
                    f"{role_label} 면접 확인 메모",
                    text,
                )

    return sorted(notes, key=lambda n: SEVERITY_ORDER.get(n["severity"], 99))


# 카드 구성 노드: 질문 3개 재검증과 심사 카드 조립 (Notion 발행·저장의 입력)
def compose_card(state: CandidateScreeningState) -> dict[str, Any]:
    if state["final_decision"] is None or state["decision_reason"] is None:
        raise ValueError("최종 판정 없음: 카드 구성 불가")
    validate_interview_questions(state["interview_questions"])

    facts = state["resume_facts"]
    opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]

    # 잔여 이견: 합의 미도달일 때만 기록 (최종 회차의 비동의·조건부 의견)
    residual = []
    if not state["is_consensus"]:
        residual = [
            f"{o['role']}/{o['participant']} {o['stance']}: {o['reason']}"
            for o in opinions
            if o["stance"] != "approve" or o["conditions"]
        ]

    card = {
        "applicant": {
            "name": state["applicant_name"],
            "target_role": state["target_role"],
            "years_of_exp": state["years_of_exp"],
            "expected_salary": facts["expected_salary"],
        },
        "facts": facts["facts"],
        "salary_check": facts["salary_check"],
        "document": facts.get("document"),
        "tech_review": state["tech_review"],
        "hr_review": state["hr_review"],
        "reconciliation": {
            "attempts": state["reconciliation_attempts"],
            "is_consensus": state["is_consensus"],
            "reasons": state["conflict_reasons"],
            "residual_disagreements": residual,
        },
        "decision": {
            "final_decision": state["final_decision"],
            "decision_reason": state["decision_reason"],
        },
        "interview_questions": state["interview_questions"],
        "notion_url": state["notion_url"],
        "human_review": {"status": "pending", "version": 0, "history": []},
        "interview_eligible": state["final_decision"] in ("합격", "조건부합격"),
        "vote_summary": summarize_votes(
            state["tech_review"]["opinions"], state["hr_review"]["opinions"]
        ),
        "score_summary": summarize_scores(
            state["tech_review"]["opinions"], state["hr_review"]["opinions"]
        ),
        "special_notes": collect_special_notes(state),
    }
    return {"card": copy.deepcopy(card)}  # state와 카드가 객체를 공유하지 않도록 복사
