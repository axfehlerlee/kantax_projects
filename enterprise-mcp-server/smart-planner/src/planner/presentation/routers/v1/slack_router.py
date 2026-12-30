import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, status
from planner.application.service import PlannerApplicationService
from planner.domain.enums import ApprovalAction
from planner.domain.plan import ApprovalDecision
from planner.presentation.dependencies import provide_planner_service
from shared.core.config import settings

router = APIRouter(prefix="/v1/slack", tags=["Slack Webhook"])

@router.post("/interactions", status_code=status.HTTP_200_OK)
async def handle_slack_interaction(
    request: Request,
    service: PlannerApplicationService = Depends(provide_planner_service),
) -> dict:
    secret = settings.SLACK_SIGNING_SECRET
    if not secret:
        raise HTTPException(503, "Slack signing secret is not configured")
    timestamp = request.headers.get("x-slack-request-timestamp", "")
    signature = request.headers.get("x-slack-signature", "")
    try:
        if abs(time.time() - int(timestamp)) > 300:
            raise ValueError("expired")
    except ValueError:
        raise HTTPException(401, "Invalid Slack signature") from None
    body = await request.body()
    expected = "v0=" + hmac.new(secret.encode(), b"v0:" + timestamp.encode() + b":" + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(401, "Invalid Slack signature")
    try:
        data = json.loads(parse_qs(body.decode(), strict_parsing=True)["payload"][0])
        if data.get("type") != "block_actions":
            raise ValueError("unexpected type")
        actions = data.get("actions", [])
        if len(actions) != 1:
            raise ValueError("unexpected action count")
        action_value = json.loads(actions[0]["value"])
        thread_id = action_value["thread_id"]
        action = ApprovalAction(action_value["action"])
        if not isinstance(thread_id, str) or not thread_id.strip() or action not in (ApprovalAction.APPROVE, ApprovalAction.REJECT):
            raise ValueError("invalid action")
        if actions[0].get("action_id") != ("approve_action" if action == ApprovalAction.APPROVE else "reject_action"):
            raise ValueError("action mismatch")
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise HTTPException(400, "Invalid Slack payload") from None
    decision = ApprovalDecision(action=action, comment="Slack 승인 응답")
    res = await service.resume_hitl_approval(thread_id, decision)
    status_text = "✅ 승인 완료" if action == ApprovalAction.APPROVE else "❌ 반려 완료"
    return {"replace_original": True, "text": f"{status_text}\n*최종 일정 상태:* {res.status.value}"}
