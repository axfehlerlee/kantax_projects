from collections.abc import Callable
from typing import Any

from hr_screener.domain.briefing import is_source_verified
from hr_screener.domain.drafting import is_salary_condition
from hr_screener.domain.state import CandidateScreeningState

# 참가자 배치: 위원장 1명 + 평가자 5명 (실무 3명, HR 2명)
SUPERVISOR = "claude_code"
TECH_PARTICIPANTS = ("codex", "claude_code", "gemini")
HR_PARTICIPANTS = ("codex", "gemini")
PARTICIPANTS_BY_ROLE = {"tech": TECH_PARTICIPANTS, "hr": HR_PARTICIPANTS}
REVIEWER_COUNT = len(TECH_PARTICIPANTS) + len(HR_PARTICIPANTS)

# 판정 임계값: 불합격 판정의 reject 인원 기준 (임시 기준, 직무별 평가 기준과 연동)
TECH_REJECT_LIMIT = 2  # 실무 3명 중 과반
TOTAL_REJECT_LIMIT = 3  # 평가자 5명 중 과반

# 판정별 질문: 후보별 근거가 없을 때 쓰는 세 번째 질문의 기본 문구 (채용 여부를 묻지 않음)
DECISION_QUESTIONS = {
    "합격": "입사 후 첫 3개월 동안 기여하고 싶은 과제와 성과를 확인할 방법을 말씀해 주세요.",
    "조건부합격": "앞서 나온 확인 사항 가운데 아직 충분히 설명하지 못한 부분이 있다면 말씀해 주세요.",
    "불합격": "이번 평가에서 보완이 필요하다고 본 점에 대해 본인의 생각을 말씀해 주세요.",
    "평가 미완료": "가장 자신 있는 프로젝트에서 본인이 맡은 역할과 결과를 설명해 주세요.",
}

# 질문 2에 그대로 옮기는 확인 조건의 최대 개수
QUESTION_CONDITION_LIMIT = 3

# 확인 조건이 하나도 없을 때의 조정안
NO_CONDITION_PROPOSAL = "조건 없이 판정안 통일 요청"

# 평가 미완료: 실무·HR 중 한쪽 평가가 전부 실패해 면접 권고 판정을 낼 수 없는 상태
INCOMPLETE_DECISION = "평가 미완료"


# 합의 검사 노드: 다섯 의견의 동일 판정안·조건 수용 여부 판정, is_consensus 갱신
def check_consensus(state: CandidateScreeningState) -> dict[str, Any]:
    tech, hr = state["tech_review"], state["hr_review"]
    # 평가 결과 부재: 합의 불가
    if tech is None or hr is None:
        return {"is_consensus": False}

    opinions = tech["opinions"] + hr["opinions"]

    # 참가자 수 불일치: 합의 불가
    if len(opinions) != REVIEWER_COUNT:
        return {"is_consensus": False}

    # 호출 실패 의견 포함: 도구·모델 오류로 간주, 합의 불가
    if any(o["status"] != "ok" for o in opinions):
        return {"is_consensus": False}

    # 판정안 비교: 다섯 의견의 stance 일치 여부
    same_stance = len({o["stance"] for o in opinions}) == 1

    # 조건 비교: 공백 정리 후 집합 단위의 일치 여부
    same_conditions = (
        len({frozenset(c.strip() for c in o["conditions"]) for o in opinions}) == 1
    )

    return {"is_consensus": same_stance and same_conditions}


# 조정 노드: 충돌 사유·조정안 기록, 조정 횟수 증가
# propose: 조정안을 작성하는 평가 측 함수 (없거나 None을 돌려주면 조건 합집합 사용)
def reconcile(
    state: CandidateScreeningState,
    propose: Callable[[CandidateScreeningState, int], str | None] | None = None,
) -> dict[str, Any]:
    attempt = state["reconciliation_attempts"] + 1
    opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]

    # 충돌 사유 수집: 조건 없는 approve 외 의견을 (역할, 판정, 이유) 단위로 묶기
    grouped: dict[tuple[str, str, str], list[str]] = {}
    for o in opinions:
        if o["stance"] == "approve" and not o["conditions"]:
            continue
        grouped.setdefault((o["role"], o["stance"], o["reason"]), []).append(
            o["participant"]
        )

    reasons = [
        f"[조정 {attempt}회] {role} {stance}({', '.join(names)}): {reason}"
        for (role, stance, reason), names in grouped.items()
    ]

    # 조정안 생성: 작성 함수의 결과, 없으면 다섯 의견의 조건 합집합
    proposal = propose(state, attempt) if propose is not None else None
    if not proposal:
        conditions = sorted({c.strip() for o in opinions for c in o["conditions"]})
        proposal = " / ".join(conditions) if conditions else NO_CONDITION_PROPOSAL
    reasons.append(f"[조정 {attempt}회] 조정안: {proposal}")

    return {
        "conflict_reasons": reasons,  # 이번 회차의 새 항목만 반환 (누적은 리듀서 담당)
        "reconciliation_attempts": attempt,
    }


# 위원장 판정 노드: 최종 판정·판정 이유 확정
def supervisor_decide(state: CandidateScreeningState) -> dict[str, Any]:
    opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]

    # 유효 의견 선별: 호출 실패 의견은 집계에서 제외
    valid = [o for o in opinions if o["status"] == "ok"]
    failed = [
        f"{o['role']}/{o['participant']}" for o in opinions if o["status"] != "ok"
    ]
    # 반대 집계: 실무 reject 수와 전체 reject 수
    tech_rejects = sum(
        1 for o in valid if o["role"] == "tech" and o["stance"] == "reject"
    )
    total_rejects = sum(1 for o in valid if o["stance"] == "reject")

    # 판정 규칙: 불합격 → 평가 미완료(전원 실패 포함) → 합격 → 조건부합격 순서로 적용
    conditions = sorted({c.strip() for o in valid for c in o["conditions"]})
    missing_roles = [
        label
        for role, label in (("tech", "실무"), ("hr", "HR"))
        if not any(o["role"] == role for o in valid)
    ]
    if tech_rejects >= TECH_REJECT_LIMIT or total_rejects >= TOTAL_REJECT_LIMIT:
        decision = "불합격"
        basis = f"실무 reject {tech_rejects}명, 전체 reject {total_rejects}명"
    elif missing_roles:
        decision = INCOMPLETE_DECISION
        basis = "유효 의견 없는 평가: " + ", ".join(missing_roles)
    elif all(o["stance"] == "approve" and not o["conditions"] for o in valid):
        decision = "합격"
        basis = "유효 의견 전원 approve, 조건 없음"
    else:
        decision = "조건부합격"
        basis = "조건: " + (
            " / ".join(conditions) if conditions else "없음(일부 reject 의견 잔존)"
        )

    # 판정 이유 구성: 판정 근거, 합의 상태, 조정 횟수, 집계 제외 참가자
    parts = [
        f"{decision}({basis})",
        "합의 도달" if state["is_consensus"] else "합의 미도달",
        f"조정 {state['reconciliation_attempts']}회",
    ]
    if failed:
        parts.append("집계 제외: " + ", ".join(failed))

    return {"final_decision": decision, "decision_reason": "; ".join(parts)}


# 면접 질문 검증: 내용 있는 질문이 정확히 3개인지 확인 (카드 구성 단계에서도 재사용)
def validate_interview_questions(questions: list[str]) -> None:
    filled = [q for q in questions if q and q.strip()]
    if len(questions) != 3 or len(filled) != 3:
        raise ValueError(f"면접 질문은 내용 있는 3개여야 함: {len(filled)}개 확인")


# 후보별 후속 질문: 원문 미확인 사실 → 처우 격차 → 두 번째 사실 순으로 고르고, 없으면 판정별 기본 문구
# 질문 1이 첫 사실을 이미 묻기 때문에 질문 3은 두 번째 사실부터 고름
def _follow_up_question(state: CandidateScreeningState, conditions: list[str]) -> str:
    resume = state["resume_facts"]
    facts = resume["facts"]

    unverified = next((f for f in facts[1:] if not is_source_verified(f)), None)
    if unverified is not None:
        return (
            f"이력서의 '{unverified['statement']}'은 제출 문서에서 원문 근거를 찾지 못했습니다. "
            "이를 확인할 수 있는 자료나 구체적인 경험을 설명해 주세요."
        )

    check = resume["salary_check"]
    expected, cap = resume.get("expected_salary"), check.get("cap")
    covered = any(is_salary_condition(c) for c in conditions)
    if (
        check["status"] == "초과"
        and expected is not None
        and cap is not None
        and not covered
    ):
        return (
            f"희망 연봉 {expected:,}원은 사내 상한 {cap:,}원보다 {expected - cap:,}원 높습니다. "
            "기대 수준의 근거와 조정 가능한 범위를 말씀해 주세요."
        )

    if len(facts) > 1:
        fact = facts[1]
        source = fact["source"]
        return (
            f"이력서의 '{fact['statement']}'({source['document']} {source['page']}쪽)을 "
            "진행하며 가장 어려웠던 기술적 판단과 그 결과를 설명해 주세요."
        )

    return DECISION_QUESTIONS[state["final_decision"]]


# 면접 질문 생성 노드: 확정 판정·서류 사실·평가 쟁점 기반 질문 3개 생성
# draft: 질문을 작성하는 평가 측 함수 (없거나 None을 돌려주면 아래 규칙으로 구성)
def generate_interview_questions(
    state: CandidateScreeningState,
    draft: Callable[[CandidateScreeningState], list[str] | None] | None = None,
) -> dict[str, Any]:
    decision = state["final_decision"]
    if decision is None:
        raise ValueError("최종 판정 없음: 질문 생성 불가")

    drafted = draft(state) if draft is not None else None
    if drafted is not None:
        validate_interview_questions(drafted)
        return {"interview_questions": list(drafted)}

    facts = state["resume_facts"]["facts"]
    opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]
    conditions = sorted({c.strip() for o in opinions for c in o["conditions"]})

    # 질문 1: 서류 사실 검증 (첫 팩트의 출처 포함)
    if facts:
        fact = facts[0]
        source = fact["source"]
        q1 = (
            f"이력서의 '{fact['statement']}'({source['document']} {source['page']}쪽)에 대해 "
            "본인이 맡은 역할과 설계 결정을 구체적으로 설명해 주세요."
        )
    else:
        q1 = "가장 자신 있는 프로젝트에서 본인이 맡은 역할과 설계 결정을 설명해 주세요."

    # 질문 2: 평가 쟁점 확인 (조건이 없으면 협업 경험 질문으로 대체)
    # 처우 조건을 앞에 두어 개수 제한에 걸려 빠지지 않게 함
    shown = sorted(conditions, key=lambda c: not is_salary_condition(c))
    shown = shown[:QUESTION_CONDITION_LIMIT]
    if conditions:
        q2 = "평가 과정에서 다음 확인 사항이 나왔습니다. 이에 대한 입장을 말씀해 주세요: " + " / ".join(
            shown
        )
        # 조건이 많으면 질문이 읽을 수 없이 길어지므로 일부만 옮김
        if len(conditions) > len(shown):
            q2 += " 등"
    else:
        q2 = "협업 중 의견이 갈렸던 경험과 해결 방법을 말씀해 주세요."

    # 질문 3: 후보별 후속 질문 (근거가 없으면 판정별 기본 문구)
    q3 = _follow_up_question(state, shown)

    questions = [q1, q2, q3]
    validate_interview_questions(questions)
    return {"interview_questions": questions}
