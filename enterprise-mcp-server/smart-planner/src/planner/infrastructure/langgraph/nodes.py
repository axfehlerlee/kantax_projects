from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.types import interrupt
from planner.domain.state import PlannerWorkflowState
from planner.infrastructure.langgraph.tools import PLANNER_MCP_TOOLS
from shared.infra.llm import get_llm

def planner_agent_node(state: PlannerWorkflowState) -> dict:
    """
    [LLM의 결정 지점]
    gpt-6-luna 모델에 2개의 원격 MCP 도구를 바인딩합니다.
    LLM은 맥락에 따라 스스로 tool_calls를 생성합니다.
    """
    llm = get_llm().bind_tools(PLANNER_MCP_TOOLS)

    feedback_prompt = ""
    if state.get("review_comments"):
        feedback_prompt = f"\n[심사관 수정 요구사항]: {state['review_comments'][-1]}\n이를 최우선 반영하세요."

    sys_msg = f"""
    당신은 여행 플래너입니다.
    1) 여행자의 날씨를 확인하려면 원격 'get_weather_mcp_tool'을 호출하세요.
    2) 일정의 총 비용을 정산하고 예산 초과 여부를 확인하려면 'evaluate_budget_tool'을 호출하세요.
    필요한 도구를 모두 호출하여 결과를 확인한 후 최종 일정을 작성하세요.
    {feedback_prompt}
    """

    ai_msg = llm.invoke([SystemMessage(content=sys_msg)] + state["messages"])

    needs_review = (
        not getattr(ai_msg, "tool_calls", None)
        and (state.get("max_budget", 0) >= 200000 or state.get("weather_risk", False))
    )

    return {
        "messages": [ai_msg],
        "requires_human_review": needs_review,
        "iteration_count": state.get("iteration_count", 0) + 1,
    }

def human_approval_node(state: PlannerWorkflowState) -> dict:
    """interrupt()를 호출하여 실행을 중단하고 외부 Slack 응답(Command)을 대기합니다."""
    raw_content = state["messages"][-1].content

    # 리스트 블록 대응
    if isinstance(raw_content, list):
        last_plan = "\n".join(
            item["text"] for item in raw_content if isinstance(item, dict) and "text" in item
        )
    else:
        last_plan = str(raw_content)

    decision_payload = interrupt({
        "task": "PLAN_APPROVAL_REQUIRED",
        "current_plan": last_plan,
        "city": state["city"],
        "max_budget": state["max_budget"],
    })
    action = decision_payload.get("action")
    comment = decision_payload.get("comment", "")
    new_budget = decision_payload.get("override_budget")

    if action == "APPROVE":
        return {
            "human_approved": True,
            "requires_human_review": False,
            "messages": [AIMessage(content=f"[승인 완료]: {comment or '원안 승인'}")],
        }
    elif action == "MODIFY":
        return {
            "human_approved": False,
            "requires_human_review": True,
            "max_budget": new_budget if new_budget else state["max_budget"],
            "review_comments": [comment],
            "messages": [HumanMessage(content=f"심사관 지시사항: {comment}")],
        }
    else:
        return {
            "human_approved": False,
            "requires_human_review": False,
            "messages": [AIMessage(content=f"[반려 처리]: {comment or '거절됨'}")],
        }