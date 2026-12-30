from typing import Any
from langgraph.graph import END, START, StateGraph
from business.domain.state import FnbProductTeamState
from shared.core.logger import get_logger
from shared.infra.llm import get_llm

logger = get_logger(__file__)


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(item.get("text", item)) if isinstance(item, dict) else str(item) for item in content)
    return str(content)


def fnb_developer_node(state: FnbProductTeamState) -> dict:
    """하위 팀 작업자: 성수동 팝업용 시그니처 메뉴 스펙 및 예상 원가표 수립"""
    llm = get_llm()
    prompt = f"""
        당신은 성수동 팝업스토어 F&B 메뉴 개발 수석 연구원입니다.
        기획 비전: '{state['menu_task']}'

        2030 세대의 비주얼 소비를 자극할 수 있는 [시그니처 디저트 1종]을 기획하세요:
        1. 메뉴명 및 핵심 플레이팅 비주얼
        2. 주요 플레이버 및 재료 조합
        3. 권장 판매가 및 타겟 원가율(%)"""

    response = llm.invoke(prompt)
    spec_notes = _extract_text(response.content)

    logger.info("[Sub-Team: F&B Product] 메뉴 기획 및 원가 산정 완료")
    return {"recipe_and_costing": spec_notes}


def build_fnb_team_subgraph():
    sub_builder = StateGraph(FnbProductTeamState)
    sub_builder.add_node("fnb_developer", fnb_developer_node)
    sub_builder.add_edge(START, "fnb_developer")
    sub_builder.add_edge("fnb_developer", END)
    return sub_builder.compile()

fnb_team_app = build_fnb_team_subgraph()
