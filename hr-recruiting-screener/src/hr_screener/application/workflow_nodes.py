import copy
import inspect
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from contextvars import copy_context
from typing import Any

from hr_screener.application.ingestion import ingest_candidate
from hr_screener.application.ports import (
    DocumentSource,
    NotionClient,
    PdfExtractor,
    RunStore,
    SalaryLookup,
    ScreeningTracer,
)
from hr_screener.application.publishing import CARD_VERSION, publish_card
from hr_screener.domain.review import PARTICIPANTS_BY_ROLE
from hr_screener.domain.rubric import latest_reconciliation_proposal
from hr_screener.domain.salary import check_salary, lookup_salary_cap
from hr_screener.domain.state import CandidateScreeningState


# 위원장 진행 노드: 서류 확정 여부 분기 지점 (상태 변경 없음)
def main_supervisor(state: CandidateScreeningState) -> dict[str, Any]:
    return {}


# 하위 스크리닝 리드(Sub-Supervisor): 서류 파싱·처우 검증 워커의 완료 상태를 조율
def document_lead(state: dict[str, Any]) -> dict[str, Any]:
    return {}


# 서류 수집·파싱 워커: 문서 소스가 있으면 Drive/PDF 추출·근거 연결, 없으면 사전 수집된 팩트 정규화
def parse_resume_facts(
    state: dict[str, Any],
    candidate: dict[str, Any],
    source: DocumentSource | None = None,
    file_ref: str | None = None,
    extract_pages: PdfExtractor | None = None,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    if source is not None and file_ref is not None and extract_pages is not None:
        tool_cm = (
            tracer.observe_tool(
                name="extract-resume-facts",
                input_data={
                    "file_ref": file_ref,
                    "target_role": state["target_role"],
                },
            )
            if tracer is not None
            else nullcontext(None)
        )
        with tool_cm as obs:
            ingested = ingest_candidate(candidate, source, file_ref, extract_pages)
            if obs is not None:
                obs.update(
                    output={
                        "document": ingested.get("document"),
                        "fact_count": len(ingested.get("resume_facts") or []),
                    }
                )
    else:
        ingested = candidate

    return {
        "parsed_resume": {
            "facts": copy.deepcopy(
                ingested["resume_facts"]
            ),  # fixture와 state가 객체를 공유하지 않도록 복사
            "expected_salary": ingested.get("expected_salary"),
            "document": copy.deepcopy(ingested.get("document")),
        }
    }


# 처우 검증 워커: Streamable HTTP MCP 또는 사내 밴드 기준로 희망 연봉 부합 여부 조회
def verify_salary_band(
    state: dict[str, Any],
    candidate: dict[str, Any],
    bands: dict[str, Any],
    salary_lookup: SalaryLookup | None = None,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    parsed = state.get("parsed_resume") or {}
    expected_salary = (
        parsed["expected_salary"]
        if "expected_salary" in parsed
        else candidate.get("expected_salary")
    )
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

    return {"salary_result": salary_check}


# 서류 검증 최종 조립 노드: 파싱·처우 워커 결과를 묶어 resume_facts 확정 (단독 호출도 지원)
def verify_documents(
    state: CandidateScreeningState,
    candidate: dict[str, Any],
    bands: dict[str, Any],
    salary_lookup: SalaryLookup | None = None,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    parsed = state.get("parsed_resume")  # type: ignore[call-overload]
    if parsed is None:
        parsed = parse_resume_facts(state, candidate)["parsed_resume"]

    salary_check = state.get("salary_result")  # type: ignore[call-overload]
    if salary_check is None:
        salary_check = verify_salary_band(
            state, candidate, bands, salary_lookup=salary_lookup, tracer=tracer
        )["salary_result"]

    return {
        "resume_facts": {
            "facts": copy.deepcopy(parsed["facts"]),
            "expected_salary": parsed["expected_salary"],
            "target_role": state["target_role"],
            "salary_check": copy.deepcopy(salary_check),
            "document": copy.deepcopy(parsed.get("document")),
        }
    }


# 노션 자동 발행 노드: 완료된 카드를 멱등 발행하고 notion_url과 카드 주소를 상태에 기록
def publish_notion(
    state: CandidateScreeningState,
    thread_id: str,
    notion_client: NotionClient,
    store: RunStore,
    card_version: int = CARD_VERSION,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    card = state.get("card")
    if card is None:
        raise ValueError("심사 카드 없음: Notion 발행 불가")
    result = publish_card(
        card, thread_id, notion_client, store, card_version=card_version, tracer=tracer
    )
    if result["status"] == "published" and result["url"]:
        updated_card = {**copy.deepcopy(card), "notion_url": result["url"]}
        return {"notion_url": result["url"], "card": updated_card}
    return {}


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
# 평가자 호출: 지정한 수만큼 동시에 실행하고 입력 순서대로 결과 반환
# 추적 문맥이 끊기지 않도록 호출마다 현재 컨텍스트를 복사
def _call_evaluators(workers: int, call: Callable, items: list[Any]) -> list[Any]:
    if workers <= 1 or len(items) <= 1:
        return [call(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        futures = [pool.submit(copy_context().run, call, item) for item in items]
        return [future.result() for future in futures]


def _review(
    role: str,
    state: CandidateScreeningState,
    opinion_fn: Callable | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    round_no = state["reconciliation_attempts"] + 1
    make_opinion = opinion_fn or fake_opinion  # 제공자가 없으면 기본 응답 사용
    # 독립 평가는 서로의 답을 보지 않으므로 동시에 호출 가능
    opinions = _call_evaluators(
        max_workers,
        lambda p: make_opinion(role, p, round_no, state["resume_facts"]),
        list(PARTICIPANTS_BY_ROLE[role]),
    )
    return {"round": round_no, "opinions": opinions}


# 실무 평가 노드: tech_review 필드 갱신
def review_tech(
    state: CandidateScreeningState,
    opinion_fn: Callable | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    return {"tech_review": _review("tech", state, opinion_fn, max_workers)}


# HR 평가 노드: hr_review 필드 갱신
def review_hr(
    state: CandidateScreeningState,
    opinion_fn: Callable | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    return {"hr_review": _review("hr", state, opinion_fn, max_workers)}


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
    role: str,
    state: CandidateScreeningState,
    response_fn: Callable | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    make_response = response_fn or fake_response  # 제공자가 없으면 기본 응답 사용
    round_no = state["reconciliation_attempts"] + 1
    own_review = state[f"{role}_review"]
    all_opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]
    proposal = latest_reconciliation_proposal(state["conflict_reasons"])
    pass_proposal = proposal is not None and _supports_proposal(make_response)

    # 응답 호출: 각자 이전 회차 의견만 읽으므로 동시에 호출해도 결과가 같음
    def respond(own: dict[str, Any]) -> dict[str, Any] | None:
        if own["status"] != "ok":
            return None
        others = [
            o
            for o in all_opinions
            if o["status"] == "ok"
            and not (
                o["role"] == own["role"] and o["participant"] == own["participant"]
            )
        ]
        if pass_proposal:
            return make_response(
                role,
                own["participant"],
                round_no,
                own,
                others,
                reconciliation_proposal=proposal,
            )
        return make_response(role, own["participant"], round_no, own, others)

    answers = _call_evaluators(max_workers, respond, own_review["opinions"])

    updated, responses = [], []
    for own, response in zip(own_review["opinions"], answers):
        # 호출 실패 의견: 응답 없이 유지 (집계 단계에서 오류로 처리)
        if response is None:
            updated.append(own)
            continue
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
    state: CandidateScreeningState,
    response_fn: Callable | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    return {"tech_review": _debate("tech", state, response_fn, max_workers)}


# HR 토론 노드: hr_review의 응답 기록과 의견 갱신
def debate_hr(
    state: CandidateScreeningState,
    response_fn: Callable | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    return {"hr_review": _debate("hr", state, response_fn, max_workers)}
