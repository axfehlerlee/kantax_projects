from typing import Any
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from planner.domain.enums import PlanStatus
from planner.domain.plan import ApprovalDecision
from planner.domain.service.workflow_service import PlannerWorkflowEngine, WorkflowExecutionResult
from planner.infrastructure.langgraph.workflow import build_workflow_graph
from shared.core.exceptions import BadRequestException
from shared.core.logger import get_logger
from shared.infra.database import DatabaseManager
from shared.infra.observability import ObservabilityManager

logger = get_logger(__file__)

def _extract_text_content(content: Any) -> str:
    """AIMessage content가 list[dict] 형태일 경우 text만 안전하게 병합 추출"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for item in content:
            if isinstance(item, str):
                texts.append(item)
            elif isinstance(item, dict) and "text" in item:
                texts.append(str(item["text"]))
        return "\n".join(texts)
    return str(content)

class LangGraphPlannerEngine(PlannerWorkflowEngine):
    def __init__(self, db_manager: DatabaseManager):
        self._db_manager = db_manager
        self._base_graph = build_workflow_graph()

    async def run_initial_plan(
        self,
        thread_id: str,
        city: str,
        max_budget: float,
        prompt: str,
    ) -> WorkflowExecutionResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            checkpointer = self._db_manager.get_checkpointer(conn)
            app = self._base_graph.compile(checkpointer=checkpointer)

            config = {
                "configurable": {"thread_id": thread_id},
                "callbacks": [handler],
                "metadata": {
                    "langfuse_session_id": thread_id,
                    "langfuse_tags": ["initial_plan", city, "gpt-6-luna"],
                },
            }
            initial_state = {
                "messages": [HumanMessage(content=f"목적지: {city}, 가용 예산: {max_budget:,.0f}원. 요구사항: {prompt}")],
                "city": city,
                "max_budget": max_budget,
                "weather_risk": False,
                "plan_b_triggered": False,
                "requires_human_review": False,
                "human_approved": False,
                "review_comments": [],
                "iteration_count": 0,
            }

            output = await app.ainvoke(initial_state, config=config)
            state_snapshot = await app.aget_state(config)
            is_interrupted = bool(state_snapshot.next)

            interrupt_data = None
            if is_interrupted and state_snapshot.tasks:
                interrupt_data = state_snapshot.tasks[0].interrupts[0].value if state_snapshot.tasks[0].interrupts else None

            # 텍스트 추출 헬퍼 함수 적용
            plan_text = _extract_text_content(output["messages"][-1].content)

            return WorkflowExecutionResult(
                thread_id=thread_id,
                status=PlanStatus.WAITING_APPROVAL if is_interrupted else PlanStatus.CONFIRMED,
                plan_content=plan_text,
                is_interrupted=is_interrupted,
                interrupt_payload=interrupt_data,
            )

    async def resume_with_decision(
        self,
        thread_id: str,
        decision: ApprovalDecision,
    ) -> WorkflowExecutionResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            checkpointer = self._db_manager.get_checkpointer(conn)
            app = self._base_graph.compile(checkpointer=checkpointer)

            config = {
                "configurable": {"thread_id": thread_id},
                "callbacks": [handler],
                "metadata": {
                    "langfuse_session_id": thread_id,
                    "langfuse_tags": ["hitl_resume"],
                },
            }
            state_snapshot = await app.aget_state(config)
            if not state_snapshot.next:
                raise BadRequestException("현재 승인 대기 중인 세션이 아닙니다.")

            resume_cmd = Command(resume={
                "action": decision.action.value,
                "comment": decision.comment,
                "override_budget": decision.override_budget,
            })
            output = await app.ainvoke(resume_cmd, config=config)
            after_snapshot = await app.aget_state(config)
            is_interrupted = bool(after_snapshot.next)

            # 텍스트 추출 헬퍼 함수 적용
            plan_text = _extract_text_content(output["messages"][-1].content)

            return WorkflowExecutionResult(
                thread_id=thread_id,
                status=PlanStatus.WAITING_APPROVAL if is_interrupted else PlanStatus.CONFIRMED,
                plan_content=plan_text,
                is_interrupted=is_interrupted,
            )

    async def rollback_to_checkpoint(
        self,
        thread_id: str,
        steps_back: int,
        override_instruction: str,
    ) -> WorkflowExecutionResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            checkpointer = self._db_manager.get_checkpointer(conn)
            app = self._base_graph.compile(checkpointer=checkpointer)

            config = {"configurable": {"thread_id": thread_id}}
            history = [s async for s in app.aget_state_history(config)]

            if len(history) <= steps_back:
                raise BadRequestException(f"되돌릴 체크포인트가 부족합니다. (저장된 스냅샷: {len(history)}개)")

            target_checkpoint = history[steps_back]
            target_checkpoint_id = target_checkpoint.config["configurable"]["checkpoint_id"]
            logger.info("[TimeTravel] 복원 목표 Checkpoint ID: %s", target_checkpoint_id)

            fork_config = {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_id": target_checkpoint_id,
                },
                "callbacks": [handler],
                "metadata": {
                    "langfuse_session_id": thread_id,
                    "langfuse_tags": ["time_travel_rollback"],
                },
            }
            output = await app.ainvoke(
                {"messages": [HumanMessage(content=override_instruction)], "requires_human_review": False},
                config=fork_config,
            )

            # 텍스트 추출 헬퍼 함수 적용
            plan_text = _extract_text_content(output["messages"][-1].content)

            return WorkflowExecutionResult(
                thread_id=thread_id,
                status=PlanStatus.CONFIRMED,
                plan_content=plan_text,
                is_interrupted=False,
                interrupt_payload={"restored_checkpoint_id": target_checkpoint_id},
            )