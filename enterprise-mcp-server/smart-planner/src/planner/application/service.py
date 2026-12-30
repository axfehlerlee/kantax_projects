from planner.domain.plan import ApprovalDecision
from planner.domain.service.notification_service import NotificationDomainService
from planner.domain.service.workflow_service import PlannerWorkflowEngine, WorkflowExecutionResult
from shared.core.logger import get_logger

logger = get_logger(__file__)

class PlannerApplicationService:
    """비즈니스 유스케이스 오케스트레이션 서비스"""

    def __init__(
        self,
        workflow_engine: PlannerWorkflowEngine,
        notification_service: NotificationDomainService,
    ):
        self._workflow_engine = workflow_engine
        self._notification_service = notification_service

    async def create_initial_plan(
        self,
        thread_id: str,
        city: str,
        max_budget: float,
        prompt: str,
    ) -> WorkflowExecutionResult:
        result = await self._workflow_engine.run_initial_plan(
            thread_id=thread_id,
            city=city,
            max_budget=max_budget,
            prompt=prompt,
        )

        # HITL 인터럽트 발생 시 알림 도메인 포트를 통해 외부에 승인 요청
        if result.is_interrupted and result.approval_id:
            await self._notification_service.send_approval_request(
                thread_id=thread_id,
                city=city,
                max_budget=max_budget,
                plan_summary=result.plan_content,
                approval_id=result.approval_id,
            )

        return result

    async def resume_hitl_approval(
        self,
        thread_id: str,
        decision: ApprovalDecision,
    ) -> WorkflowExecutionResult:
        return await self._workflow_engine.resume_with_decision(
            thread_id=thread_id,
            decision=decision,
        )

    async def rollback_and_fork(
        self,
        thread_id: str,
        steps_back: int,
        override_instruction: str,
    ) -> WorkflowExecutionResult:
        return await self._workflow_engine.rollback_to_checkpoint(
            thread_id=thread_id,
            steps_back=steps_back,
            override_instruction=override_instruction,
        )