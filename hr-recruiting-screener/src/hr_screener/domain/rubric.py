from typing import Any

# Langfuse 중앙 관리 대상 의사결정 프롬프트 6종 키
DECISION_PROMPT_KEYS = (
    "tech_opinion",
    "hr_opinion",
    "peer_debate",
    "reconcile",
    "supervisor_decide",
    "interview_questions",
)


# 프롬프트 이름 규칙: 직무와 프롬프트 키로 Langfuse 표준 이름 생성
def prompt_name_for(target_role: str, prompt_key: str) -> str:
    if prompt_key not in DECISION_PROMPT_KEYS:
        raise ValueError(f"알 수 없는 의사결정 프롬프트 키: {prompt_key}")
    slug = prompt_key.replace("_", "-")
    return f"hr-screener/{target_role}/{slug}"


# 직무 평가 기준 조회: 대상 직무의 체크리스트 묶음 반환 (없으면 빈 딕셔너리)
def get_role_rubric(rubrics: dict[str, Any] | None, target_role: str) -> dict[str, Any]:
    if not rubrics:
        return {}
    return dict((rubrics.get("roles") or {}).get(target_role) or {})


# 부서별 체크리스트 조회: 실무(tech) 또는 HR(hr)의 반복 채용 점검 항목 반환
def get_checklist(
    rubrics: dict[str, Any] | None, target_role: str, department: str
) -> list[dict[str, Any]]:
    role_rubric = get_role_rubric(rubrics, target_role)
    key = "tech_checklist" if department == "tech" else "hr_checklist"
    return list(role_rubric.get(key) or [])


# 점수 척도 조회: 부서별 1~5점 평가 기준 반환
def get_scoring_scale(
    rubrics: dict[str, Any] | None, department: str
) -> dict[str, Any]:
    if not rubrics:
        return {}
    scale = rubrics.get("scoring_scale") or {}
    key = "tech_score" if department == "tech" else "hr_fit_score"
    return dict(scale.get(key) or {})


# 직전 조정안 추출: 누적된 conflict_reasons에서 가장 최근 조정안 문구 반환
def latest_reconciliation_proposal(conflict_reasons: list[str]) -> str | None:
    marker = "] 조정안:"
    for entry in reversed(conflict_reasons):
        if marker in entry:
            return entry.split(marker, 1)[1].strip()
    return None
