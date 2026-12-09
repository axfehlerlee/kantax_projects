import copy
import inspect
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from hr_screener.application.ports import SalaryLookup, ScreeningTracer
from hr_screener.domain.review import PARTICIPANTS_BY_ROLE
from hr_screener.domain.rubric import latest_reconciliation_proposal
from hr_screener.domain.salary import check_salary, lookup_salary_cap
from hr_screener.domain.state import CandidateScreeningState


# 위원장 진행 노드: 서류 확정 여부 분기 지점 (상태 변경 없음)
def main_supervisor(state: CandidateScreeningState) -> dict[str, Any]:
    return {}


# 서류 검증 노드: 팩트·처우 검증 결과의 resume_facts 구성
def verify_documents(
    state: CandidateScreeningState,
    candidate: dict[str, Any],
    bands: dict[str, Any],
    salary_lookup: SalaryLookup | None = None,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    expected_salary = candidate.get("expected_salary")
    tool_input = {
        "role": state["target_role"],
        "years_of_exp": state["years_of_exp"],
        "expected_salary": expected_salary,
    }
    tool_cm = (
        tracer.observe_tool(
            name="check-salary-band",
            input_data=tool_input,
            metadata={"mode": "mcp" if salary_lookup is not None else "local"},
        )
        if tracer is not None
        else nullcontext(None)
    )

    with tool_cm as obs:
        # 처우 조회: 조회 함수(MCP 등)가 주어지면 그 응답을, 없으면 내장 밴드 조회를 사용
        if salary_lookup is not None:
            found = salary_lookup(
                state["target_role"], state["years_of_exp"], expected_salary
            )
            salary_check = {
                "cap": found.get("cap"),
                "status": found["status"],
                "bands_version": found.get("policy_version"),
            }
            if "lookup_error" in found:
                salary_check["lookup_error"] = found["lookup_error"]
        else:
            cap = lookup_salary_cap(state["target_role"], state["years_of_exp"], bands)
            status = check_salary(expected_salary, cap)
            salary_check = {
                "cap": cap,
                "status": status.value,  # JSON 저장·발행을 고려해 문자열로 기록
                "bands_version": bands["version"],
            }
        if obs is not None:
            level = "WARNING" if salary_check["status"] != "부합" else None
            obs.update(output=salary_check, level=level)

    return {
        "resume_facts": {
            "facts": copy.deepcopy(
                candidate["resume_facts"]
            ),  # fixture와 state가 객체를 공유하지 않도록 복사
            "expected_salary": expected_salary,
            "target_role": state["target_role"],
            "salary_check": salary_check,
            "document": copy.deepcopy(
                candidate.get("document")
            ),  # 문서 수집 정보 (없으면 None)
        }
    }


# 기본 규칙 기반 의견 생성: 실제 평가자(CLI 등) 미주입 시 사용하는 대체 응답
def fake_opinion(
    role: str, participant: str, round_no: int, resume_facts: dict[str, Any]
) -> dict[str, Any]:
    # 근거 검증된 팩트만 인용 (verified 표시가 없는 팩트는 검증된 것으로 간주)
    fact_ids = [f["fact_id"] for f in resume_facts["facts"] if f.get("verified", True)]

    if role == "tech":
        return {
            "participant": participant,
            "role": role,
            "round": round_no,
            "stance": "approve",
            "reason": "좌석 예약 API 구현 경험이 직무와 맞아 기술 면접 진행을 제안",
            "evidence_refs": fact_ids,
            "conditions": [],
            "status": "ok",
        }

    status = resume_facts["salary_check"]["status"]
    if status == "부합":
        stance, reason, conditions = "approve", "희망 연봉이 밴드 안에 있음", []
    elif status == "초과":
        stance = "conditional"
        reason = "희망 연봉이 밴드 상한을 초과"
        conditions = ["면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"]
    else:  # 입력 부족, 조회 실패
        stance = "conditional"
        reason = f"처우 판단 불가: {status}"
        conditions = [status]
    return {
        "participant": participant,
        "role": role,
        "round": round_no,
        "stance": stance,
        "reason": reason,
        "evidence_refs": [],
        "conditions": conditions,
        "status": "ok",
    }


# 기본 규칙 기반 토론 응답: 실제 평가자 미주입 시 쟁점 확인과 기존 입장 유지
def fake_response(
    role: str,
    participant: str,
    round_no: int,
    own: dict[str, Any],
    others: list[dict[str, Any]],
    reconciliation_proposal: str | None = None,
) -> dict[str, Any]:
    issues: list[str] = []
    for o in others:
        if (o["stance"] != "approve" or o["conditions"]) and o["reason"] not in issues:
            issues.append(o["reason"])
    result = {
        "participant": participant,
        "role": role,
        "round": round_no,
        "responds_to": [f"{o['role']}/{o['participant']}" for o in others],
        "acknowledged_issues": issues,
        "stance": own["stance"],
        "reason": own["reason"],
        "conditions": list(own["conditions"]),
        "status": "ok",
    }
    if reconciliation_proposal is not None:
        result["reviewed_proposal"] = reconciliation_proposal
    return result


# 역할별 평가 공통 처리: 참가자 의견 수집과 회차 기록
def _review(
    role: str, state: CandidateScreeningState, opinion_fn: Callable | None = None
) -> dict[str, Any]:
    round_no = state["reconciliation_attempts"] + 1
    make_opinion = opinion_fn or fake_opinion  # 제공자가 없으면 기본 응답 사용
    opinions = [
        make_opinion(role, p, round_no, state["resume_facts"])
        for p in PARTICIPANTS_BY_ROLE[role]
    ]
    return {"round": round_no, "opinions": opinions}


# 실무 평가 노드: tech_review 필드 갱신
def review_tech(
    state: CandidateScreeningState, opinion_fn: Callable | None = None
) -> dict[str, Any]:
    return {"tech_review": _review("tech", state, opinion_fn)}


# HR 평가 노드: hr_review 필드 갱신
def review_hr(
    state: CandidateScreeningState, opinion_fn: Callable | None = None
) -> dict[str, Any]:
    return {"hr_review": _review("hr", state, opinion_fn)}


def _supports_proposal(fn: Callable) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return "reconciliation_proposal" in sig.parameters or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )


# 역할별 토론 공통 처리: 다른 평가자 의견·직전 조정안 열람 후 응답 수집, 최신 의견 갱신
def _debate(
    role: str, state: CandidateScreeningState, response_fn: Callable | None = None
) -> dict[str, Any]:
    make_response = response_fn or fake_response  # 제공자가 없으면 기본 응답 사용
    round_no = state["reconciliation_attempts"] + 1
    own_review = state[f"{role}_review"]
    all_opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]
    proposal = latest_reconciliation_proposal(state["conflict_reasons"])
    pass_proposal = proposal is not None and _supports_proposal(make_response)

    updated, responses = [], []
    for own in own_review["opinions"]:
        # 호출 실패 의견: 응답 없이 유지 (집계 단계에서 오류로 처리)
        if own["status"] != "ok":
            updated.append(own)
            continue
        others = [
            o
            for o in all_opinions
            if o["status"] == "ok"
            and not (
                o["role"] == own["role"] and o["participant"] == own["participant"]
            )
        ]
        if pass_proposal:
            response = make_response(
                role,
                own["participant"],
                round_no,
                own,
                others,
                reconciliation_proposal=proposal,
            )
        else:
            response = make_response(role, own["participant"], round_no, own, others)
        responses.append(response)
        # 응답 호출 실패: 응답 기록만 남기고 기존 의견 유지
        if response.get("status", "ok") != "ok":
            updated.append(own)
            continue
        merged = {
            **own,
            "round": round_no,
            "stance": response["stance"],
            "reason": response["reason"],
            "conditions": response["conditions"],
        }
        for extra in ("score", "checked_items", "special_notes"):
            if extra in response:
                merged[extra] = response[extra]
        updated.append(merged)

    return {
        "round": round_no,
        # 최초 독립 평가는 보존, 응답은 회차마다 누적
        "initial_opinions": own_review.get("initial_opinions", own_review["opinions"]),
        "opinions": updated,
        "responses": own_review.get("responses", []) + responses,
    }


# 실무 토론 노드: tech_review의 응답 기록과 의견 갱신
def debate_tech(
    state: CandidateScreeningState, response_fn: Callable | None = None
) -> dict[str, Any]:
    return {"tech_review": _debate("tech", state, response_fn)}


# HR 토론 노드: hr_review의 응답 기록과 의견 갱신
def debate_hr(
    state: CandidateScreeningState, response_fn: Callable | None = None
) -> dict[str, Any]:
    return {"hr_review": _debate("hr", state, response_fn)}
