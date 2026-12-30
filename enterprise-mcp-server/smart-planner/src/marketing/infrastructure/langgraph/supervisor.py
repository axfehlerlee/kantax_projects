from typing import Literal
from pydantic import BaseModel, Field
from marketing.domain.state import MarketingTeamState
from shared.core.logger import get_logger
from shared.infra.llm import get_llm

logger = get_logger(__file__)

class MarketingSupervisorDecisionSchema(BaseModel):
    next_worker: Literal["trend_researcher", "copywriter", "FINISH"] = Field(
        description="다음에 작업을 수행할 팀원 이름이거나, 모든 산출물이 만족되면 'FINISH'를 선택합니다."
    )
    reasoning: str = Field(description="입력 원문이나 식별 정보를 제외한 작업 진행 상태 기반의 한 문장 선택 사유")

def marketing_supervisor_node(state: MarketingTeamState) -> dict:
    """프로젝트 진행 상태를 검토하고 업무를 동적으로 배분하는 마케팅 팀장 노드"""
    llm = get_llm()
    structured_llm = llm.with_structured_output(MarketingSupervisorDecisionSchema)

    history_context = "\n".join(state.get("history", []))
    prompt = f"""
        당신은 성수동 팝업스토어 런칭 TF의 마케팅 팀장(Supervisor)입니다.
        목표 팝업 컨셉: {state['concept_theme']}

        [현재까지 진행된 작업 이력]:
        {history_context if history_context else '아직 진행된 작업 없음'}

        [업무 지시 기준]:
        1. '성수 트렌드 분석'이 없으면 'trend_researcher'에게 조사를 지시하세요.
        2. 트렌드 조사는 완료되었으나 '바이럴 카피 기획'이 없으면 'copywriter'에게 작성을 지시하세요.
        3. 인스타 카피와 슬로건까지 완성되었으면 'FINISH'를 선택하여 기획을 마감하세요."""

    decision: MarketingSupervisorDecisionSchema = structured_llm.invoke(prompt)
    # 상태 계약을 우선하여 조기 종료와 반복 실행을 막는다.
    history = state.get("history", [])
    expected = ("trend_researcher" if not any(s.startswith("[성수동 트렌드 분석]") for s in history)
                else "copywriter" if not state.get("final_output", "").strip()
                else "FINISH")
    if decision.next_worker != expected:
        logger.warning("[Marketing Supervisor] 상태에 맞게 다음 작업 보정: %s -> %s", decision.next_worker, expected)
    # 모델의 선택 사유와 상태 검증 후 실제 배정 결과의 구분
    reason = " ".join(decision.reasoning.split())[:200] or "근거 미제공"
    logger.info(
        "[Marketing Supervisor] 모델 제안: %s | 판단 근거: %s | 다음 작업: %s",
        decision.next_worker,
        reason,
        expected,
    )

    return {
        "next_worker": expected,
        "iteration_count": state.get("iteration_count", 0) + 1,
    }
