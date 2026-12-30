import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from planner.application.service import PlannerApplicationService
from planner.domain.enums import ApprovalAction
from planner.domain.plan import ApprovalDecision
from planner.presentation.dependencies import provide_planner_service
from shared.core.config import settings

router = APIRouter(prefix="/v1/slack", tags=["Slack Webhook"])


class SlackDecision(BaseModel):
    """슬랙 카드의 세션 및 승인 대기 지점 식별자"""

    thread_id: str = Field(min_length=2, max_length=2000, pattern=r"^[^\x00]+$")
    approval_id: str = Field(min_length=1, max_length=128, pattern=r"^\S+$")
    action: ApprovalAction


def verify_signature(body: bytes, timestamp: str, signature: str) -> None:
    """폼 파싱 전 원문 서명과 재전송 허용 시간 검증"""
    secret = settings.SLACK_SIGNING_SECRET.strip()
    if not secret:
        raise HTTPException(503, "Slack signing secret is not configured")
    try:
        if not timestamp.isascii() or not timestamp.isdecimal() or abs(time.time() - int(timestamp)) > 300:
            raise ValueError("expired")
    except ValueError:
        raise HTTPException(401, "Invalid Slack signature") from None
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(401, "Invalid Slack signature")


def parse_decision(body: bytes) -> SlackDecision:
    """단일 버튼 이벤트, 승인자 권한, 버튼과 결정의 일치 여부 검증"""
    allowed = {uid.strip() for uid in settings.SLACK_APPROVER_IDS.split(",") if uid.strip()}
    if not allowed:
        raise HTTPException(503, "Slack approvers are not configured")
    try:
        fields = parse_qs(body.decode(), strict_parsing=True, keep_blank_values=True, max_num_fields=4)
        (payload,) = fields["payload"]
        data = json.loads(payload)
        if data["type"] != "block_actions" or not isinstance(data["actions"], list):
            raise ValueError
        if not isinstance(data["user"]["id"], str) or data["user"]["id"] not in allowed:
            raise HTTPException(403, "Slack approver denied")
        (button,) = data["actions"]
        if button["type"] != "button" or button["block_id"] != "approval_actions":
            raise ValueError
        selection = SlackDecision.model_validate_json(button["value"])
        expected = {"approve_action": ApprovalAction.APPROVE, "reject_action": ApprovalAction.REJECT}
        if expected[button["action_id"]] != selection.action or not selection.thread_id.strip():
            raise ValueError
        return selection
    except (ValueError, TypeError, KeyError, RecursionError):
        raise HTTPException(400, "Invalid Slack payload") from None


@router.post("/interactions", status_code=status.HTTP_200_OK)
async def handle_slack_interaction(
    request: Request,
    service: PlannerApplicationService = Depends(provide_planner_service),
) -> dict:
    body = await request.body()
    verify_signature(
        body,
        request.headers.get("x-slack-request-timestamp", ""),
        request.headers.get("x-slack-signature", ""),
    )
    selection = parse_decision(body)
    decision = ApprovalDecision(action=selection.action, approval_id=selection.approval_id)
    res = await service.resume_hitl_approval(selection.thread_id, decision)
    status_text = "✅ 승인 완료" if selection.action == ApprovalAction.APPROVE else "❌ 반려 완료"
    return {"text": f"{status_text}\n*최종 일정 상태:* {res.status.value}"}
