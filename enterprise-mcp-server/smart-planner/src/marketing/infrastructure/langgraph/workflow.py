from langgraph.graph import END, START, StateGraph
from marketing.domain.state import MarketingTeamState
from marketing.infrastructure.langgraph.supervisor import marketing_supervisor_node
from marketing.infrastructure.langgraph.workers import copywriter_node, trend_researcher_node

def route_marketing_step(state: MarketingTeamState) -> str:
    # 5회 이상 루프 발생 시 무한 루프 차단
    if state.get("iteration_count", 0) >= 5:
        return "FINISH"
    return state.get("next_worker", "FINISH")

def build_marketing_supervisor_graph() -> StateGraph:
    builder = StateGraph(MarketingTeamState)

    # 노드 등록
    builder.add_node("marketing_supervisor", marketing_supervisor_node)
    builder.add_node("trend_researcher", trend_researcher_node)
    builder.add_node("copywriter", copywriter_node)

    # 팀장 진입점 연결
    builder.add_edge(START, "marketing_supervisor")

    # Star 토폴로지 연결 (작업자는 완료 후 팀장에게 복귀)
    builder.add_edge("trend_researcher", "marketing_supervisor")
    builder.add_edge("copywriter", "marketing_supervisor")

    # 팀장의 판단에 따른 조건부 라우팅
    builder.add_conditional_edges(
        "marketing_supervisor",
        route_marketing_step,
        {
            "trend_researcher": "trend_researcher",
            "copywriter": "copywriter",
            "FINISH": END,
        },
    )

    return builder
