from typing import Annotated, NotRequired, TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

def merge_feedback(current: list[str], update: list[str] | str) -> list[str]:
    """피드백을 누적하는 리듀서"""
    if isinstance(update, str):
        return current + [update]
    return current + update if update else current

class PlannerWorkflowState(TypedDict):
    """PostgresSaver에 저장되는 영속 상태 스키마"""
    messages: Annotated[list[BaseMessage], add_messages]
    city: str
    max_budget: float
    weather_risk: bool
    plan_b_triggered: bool
    requires_human_review: bool
    human_approved: bool
    human_rejected: NotRequired[bool]
    review_comments: Annotated[list[str], merge_feedback]
    iteration_count: int
    revision_count: NotRequired[int]
