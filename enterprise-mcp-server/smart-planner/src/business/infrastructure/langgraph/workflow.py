from langgraph.graph import END, START, StateGraph
from business.domain.state import PopupHeadquarterState
from business.infrastructure.langgraph.headquarter_supervisor import headquarter_supervisor_node
from business.infrastructure.langgraph.subgraphs.fnb_team import fnb_team_app
from shared.core.exceptions import SharedException
from shared.core.logger import get_logger

logger = get_logger(__file__)


async def call_fnb_team_subgraph(state: PopupHeadquarterState) -> dict:
    """
    [상태 격리 및 변환 래퍼 노드]
    상위 본부 상태(PopupHeadquarterState) -> 하위 팀 상태(FnbProductTeamState) 변환 호출
    """
    logger.info("[Hierarchy] 총괄 본부장 -> F&B 상품기획팀 서브그래프로 작업 위임")
    sub_input = {"menu_task": state["project_vision"], "recipe_and_costing": ""}

    sub_output = await fnb_team_app.ainvoke(sub_input)

    launch_spec = sub_output.get("recipe_and_costing", "").strip()
    if not launch_spec:
        raise SharedException(
            message="F&B 상품기획팀이 런칭 스펙을 생성하지 못했습니다.",
            status_code=502,
            error_code="BUSINESS_LAUNCH_SPEC_EMPTY",
        )

    logger.info("[Hierarchy] 하위 팀의 메뉴 사양과 원가 산정 결과를 본부에 반환")
    return {"final_launch_spec": launch_spec}


def route_division(state: PopupHeadquarterState) -> str:
    return state.get("assigned_division", "FINISH")


def build_hierarchical_popup_graph() -> StateGraph:
    top_builder = StateGraph(PopupHeadquarterState)

    top_builder.add_node("headquarter_supervisor", headquarter_supervisor_node)
    top_builder.add_node("fnb_team_node", call_fnb_team_subgraph)

    top_builder.add_edge(START, "headquarter_supervisor")
    top_builder.add_edge("fnb_team_node", "headquarter_supervisor")

    top_builder.add_conditional_edges(
        "headquarter_supervisor",
        route_division,
        {
            "fnb_product_team": "fnb_team_node",
            "FINISH": END,
        },
    )

    return top_builder
