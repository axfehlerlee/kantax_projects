from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
from planner.domain.enums import PlanStatus
from planner.domain.plan import ApprovalDecision

@dataclass(frozen=True)
class WorkflowExecutionResult:
    """워크플로우 실행 결과를 담아 응용 서비스로 전달하는 도메인 결과 객체"""
    thread_id: str
    status: PlanStatus
    plan_content: str
    is_interrupted: bool
    interrupt_payload: dict[str, Any] | None = None
    approval_id: str | None = None

@runtime_checkable
class PlannerWorkflowEngine(Protocol):
    """LangGraph 등 구체 오케스트레이션 라이브러리에 독립적인 워크플로우 엔진 포트"""

    async def run_initial_plan(
        self,
        thread_id: str,
        city: str,
        max_budget: float,
        prompt: str,
    ) -> WorkflowExecutionResult: ...

    async def resume_with_decision(
        self,
        thread_id: str,
        decision: ApprovalDecision,
    ) -> WorkflowExecutionResult: ...

    async def rollback_to_checkpoint(
        self,
        thread_id: str,
        steps_back: int,
        override_instruction: str,
    ) -> WorkflowExecutionResult: ...