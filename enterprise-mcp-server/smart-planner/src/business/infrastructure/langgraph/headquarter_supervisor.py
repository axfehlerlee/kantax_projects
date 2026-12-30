from typing import Literal
from pydantic import BaseModel, Field
from business.domain.enums import DivisionRole
from business.domain.state import PopupHeadquarterState
from shared.core.logger import get_logger
from shared.infra.llm import get_llm

logger = get_logger(__file__)


class HeadquarterDecisionSchema(BaseModel):
    next_division: Literal["fnb_product_team", "FINISH"] = Field(
        description="F&B 상품 개발 및 원가 산정이 필요하면 'fnb_product_team', 최종 스펙이 승인되었으면 'FINISH'를 선택합니다."
    )
    rationale: str = Field(description="총괄 본부장의 의사결정 근거")


def headquarter_supervisor_node(state: PopupHeadquarterState) -> dict:
    """성수동 팝업 프로젝트 전체 비전을 검토하고 부서 단위로 업무를 위임하는 총괄 본부장 노드"""
    llm = get_llm()
    structured_llm = llm.with_structured_output(HeadquarterDecisionSchema)

    has_spec = bool(state.get("final_launch_spec", "").strip())
    prompt = f"""
        당신은 성수동 팝업스토어 런칭 TF의 총괄 본부장(Top Supervisor)입니다.
        프로젝트 전사 비전: {state['project_vision']}

        현재 F&B 상품 스펙 보고서 유무: {'승인 완료됨' if has_spec else '미수립'}
        상품 스펙이 없으면 'fnb_product_team'에게 기획을 위임하고, 완성되었으면 'FINISH'를 선택하세요."""

    decision: HeadquarterDecisionSchema = structured_llm.invoke(prompt)
    expected_division = DivisionRole.FINISH if has_spec else DivisionRole.FNB_PRODUCT_TEAM
    division = decision.next_division
    if division != expected_division:
        logger.warning("[Top Headquarter] 상태와 불일치한 모델 판단 보정: %s → %s", division, expected_division)
        division = expected_division.value
    logger.info("[Top Headquarter] 본부장 지시: %s", division)

    return {"assigned_division": division}
