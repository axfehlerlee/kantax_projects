from typing import Any
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage, ToolMessage
from langgraph.types import Command
from planner.domain.enums import ApprovalAction, PlanStatus
from planner.domain.plan import ApprovalDecision
from planner.domain.service.workflow_service import PlannerWorkflowEngine, WorkflowExecutionResult
from planner.infrastructure.langgraph.workflow import build_workflow_graph
from shared.core.exceptions import BadRequestException
from shared.core.logger import get_logger
from shared.infra.database import DatabaseManager
from shared.infra.observability import ObservabilityManager

logger = get_logger(__file__)
MAX_REVISIONS = 4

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

def _build_execution_result(
    thread_id: str,
    output: dict[str, Any],
    restored_checkpoint_id: str | None = None,
) -> WorkflowExecutionResult:
    """그래프 실행 결과와 승인 대기 상태 변환."""
    interrupts = output.get("__interrupt__", ())
    approval_payload = interrupts[0].value if interrupts else None
    if interrupts:
        status = PlanStatus.WAITING_APPROVAL
    elif output.get("human_rejected", False):
        status = PlanStatus.REJECTED
    else:
        status = PlanStatus.CONFIRMED

    metadata = approval_payload
    if restored_checkpoint_id is not None:
        metadata = {"restored_checkpoint_id": restored_checkpoint_id}
        if approval_payload is not None:
            metadata["approval_request"] = approval_payload

    return WorkflowExecutionResult(
        thread_id=thread_id,
        status=status,
        plan_content=_extract_text_content(output["messages"][-1].content),
        is_interrupted=bool(interrupts),
        interrupt_payload=metadata,
        approval_id=interrupts[0].id if interrupts else None,
    )

def _rollback_message_update(messages: list[BaseMessage], instruction: str) -> list[BaseMessage]:
    """미완료 도구 호출 정리 및 롤백 지시 추가."""
    tool_request_index = len(messages) - 1
    while tool_request_index >= 0 and isinstance(messages[tool_request_index], ToolMessage):
        tool_request_index -= 1

    updates: list[BaseMessage] = []
    if tool_request_index >= 0:
        request = messages[tool_request_index]
        if isinstance(request, AIMessage) and request.tool_calls:
            tool_results = messages[tool_request_index + 1:]
            answered = {message.tool_call_id for message in tool_results if isinstance(message, ToolMessage)}
            if any(call["id"] not in answered for call in request.tool_calls):
                updates.extend(
                    RemoveMessage(id=message.id)
                    for message in messages[tool_request_index:]
                    if message.id is not None
                )
    updates.append(HumanMessage(content=instruction))
    return updates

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
            return _build_execution_result(thread_id, output)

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
            # 동일 세션의 웹·Slack 동시 결정 직렬화 및 종료 시 자동 잠금 해제
            async with conn.transaction():
                cursor = await conn.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0)) AS acquired",
                    (thread_id,),
                )
                if not (await cursor.fetchone())["acquired"]:
                    raise BadRequestException("이미 승인 요청을 처리하고 있습니다.")

                state_snapshot = await app.aget_state(config)
                if state_snapshot.next != ("human_approval",) or len(state_snapshot.interrupts) != 1:
                    raise BadRequestException("현재 승인 대기 중인 세션이 아닙니다.")
                if decision.approval_id is not None and decision.approval_id != state_snapshot.interrupts[0].id:
                    raise BadRequestException("현재 승인 요청과 다른 카드입니다.")
                if (
                    decision.action == ApprovalAction.MODIFY
                    and state_snapshot.values.get("revision_count", 0) >= MAX_REVISIONS
                ):
                    raise BadRequestException("수정 요청 한도에 도달했습니다. 현재 일정을 승인하거나 반려해주세요.")

                resume_cmd = Command(resume={
                    "action": decision.action.value,
                    "comment": decision.comment,
                    "override_budget": decision.override_budget,
                })
                output = await app.ainvoke(resume_cmd, config=config)
            return _build_execution_result(thread_id, output)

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
            target_values = target_checkpoint.values
            if "city" not in target_values or "max_budget" not in target_values:
                raise BadRequestException("여행 조건이 저장된 체크포인트로 되돌려주세요.")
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
                {
                    "messages": _rollback_message_update(
                        target_values.get("messages", []), override_instruction
                    ),
                    "requires_human_review": False,
                    "human_approved": False,
                    "human_rejected": False,
                },
                config=fork_config,
            )

            return _build_execution_result(thread_id, output, restored_checkpoint_id=target_checkpoint_id)
