import operator
import uuid
from typing import Annotated, Any, List, TypedDict


# 공통 심사 상태: 노드 간 공유 필드 (공통 12개 필드 + decision_reason + card)
class CandidateScreeningState(TypedDict):
    applicant_name: str
    target_role: str
    years_of_exp: float | None
    is_consensus: bool
    reconciliation_attempts: int
    final_decision: str | None
    decision_reason: str | None
    interview_questions: List[str]
    conflict_reasons: Annotated[List[str], operator.add]
    notion_url: str | None
    resume_facts: dict[str, Any] | None
    tech_review: dict[str, Any] | None
    hr_review: dict[str, Any] | None
    card: dict[str, Any] | None


# 심사 ID 검증: UUIDv4 형식이 아니면 ValueError
def validate_thread_id(thread_id: str) -> str:
    parsed = uuid.UUID(thread_id)
    if parsed.version != 4 or str(parsed) != thread_id.lower():
        raise ValueError(f"UUIDv4 형식이 아님: {thread_id}")
    return str(parsed)


# 초기 상태 생성: 지원자 입력으로 14개 필드의 시작값 구성
def make_initial_state(candidate: dict[str, Any]) -> CandidateScreeningState:
    return {
        "applicant_name": candidate["applicant_name"],
        "target_role": candidate["target_role"],
        "years_of_exp": candidate["years_of_exp"],
        "is_consensus": False,
        "reconciliation_attempts": 0,
        "final_decision": None,
        "decision_reason": None,
        "interview_questions": [],
        "conflict_reasons": [],
        "notion_url": None,
        "resume_facts": None,
        "tech_review": None,
        "hr_review": None,
        "card": None,
    }
