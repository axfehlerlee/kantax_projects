import json
from fastapi import APIRouter, Depends, Form, status
from planner.application.service import PlannerApplicationService
from planner.domain.enums import ApprovalAction
from planner.domain.plan import ApprovalDecision
from planner.presentation.dependencies import provide_planner_service
from shared.core.logger import get_logger

logger = get_logger(__file__)
router = APIRouter(prefix="/v1/slack", tags=["Slack Webhook"])

@router.post("/interactions", status_code=status.HTTP_200_OK)
async def handle_slack_interaction(
    payload: str = Form(),
    service: PlannerApplicationService = Depends(provide_planner_service),
) -> dict:
    data = json.loads(payload)
    actions = data.get("actions", [])
    if not actions:
        return {"status": "ignored"}

    action_value = json.loads(actions[0].get("value", "{}"))
    thread_id = action_value.get("thread_id")
    action_str = action_value.get("action", "APPROVE")
    user_name = data.get("user", {}).get("name", "관리자")

    logger.info("[Slack] %s님이 %s 액션 클릭 (thread: %s)", user_name, action_str, thread_id)
    decision = ApprovalDecision(action=ApprovalAction(action_str), comment=f"Slack @{user_name}에 의해 {action_str} 처리됨")
    res = await service.resume_hitl_approval(thread_id, decision)

    status_text = "✅ 승인 완료" if action_str == "APPROVE" else "❌ 반려 완료"
    return {"replace_original": True, "text": f"{status_text} (처리자: @{user_name})\n\n*최종 일정 상태:* {res.status.value}"}