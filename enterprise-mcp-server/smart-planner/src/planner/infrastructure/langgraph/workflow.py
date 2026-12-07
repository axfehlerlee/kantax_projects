from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode
from planner.domain.state import PlannerWorkflowState
from planner.infrastructure.langgraph.nodes import human_approval_node, planner_agent_node
from planner.infrastructure.langgraph.tools import PLANNER_MCP_TOOLS

def route_after_planner(state: PlannerWorkflowState) -> str:
    last_msg = state["messages"][-1]
    if getattr(last_msg, "tool_calls", None):
        return "tools"
    if state.get("requires_human_review", False):
        return "human_approval"
    return END

def route_after_approval(state: PlannerWorkflowState) -> str:
    if state.get("human_approved", False):
        return END
    if state.get("requires_human_review", False) and state.get("iteration_count", 0) < 4:
        return "planner"
    return END

def build_workflow_graph() -> StateGraph:
    workflow = StateGraph(PlannerWorkflowState)

    # 노드 등록 (ToolNode에 원격 FastMCP 도구 바인딩)
    workflow.add_node("planner", planner_agent_node)
    workflow.add_node("tools", ToolNode(PLANNER_MCP_TOOLS))
    workflow.add_node("human_approval", human_approval_node)

    # 엣지 연결
    workflow.set_entry_point("planner")

    workflow.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "tools": "tools",
            "human_approval": "human_approval",
            END: END,
        },
    )
    workflow.add_edge("tools", "planner")
    workflow.add_conditional_edges(
        "human_approval",
        route_after_approval,
        {
            "planner": "planner",
            END: END,
        }
    )

    return workflow