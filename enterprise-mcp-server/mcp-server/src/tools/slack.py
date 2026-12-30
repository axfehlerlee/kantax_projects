import json
import os
import httpx
from fastmcp import FastMCP

def register_slack_tools(mcp: FastMCP) -> None:
    """Slack 인터랙션 및 HITL 알림 관련 도구를 FastMCP 인스턴스에 등록합니다."""

    @mcp.tool()
    async def send_slack_approval(
        task_title: str,
        thread_id: str,
        metadata_fields: dict[str, str],
        summary_text: str,
        approval_id: str | None = None,
    ) -> dict:
        """인간 승인(HITL)이 필요한 워크플로우를 위해 Slack으로 인터렉티브 Block Kit 카드를 발송합니다."""
        target_webhook = os.getenv("SLACK_WEBHOOK_URL", "")
        if not target_webhook:
            return {"success": False, "message": "SLACK_WEBHOOK_URL이 설정되지 않았습니다."}

        fields = [{"type":"mrkdwn", "text": f"*세션 ID:*\n{thread_id}"}]
        for key, val in metadata_fields.items():
            fields.append({"type":"mrkdwn","text":f"*{key}:*\n{val}"})

        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"🔔 {task_title}"},
            },
            {"type": "section", "fields": fields},
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*작업 요약 내용:*\n```{summary_text[:400]}...```"},
            },
            {"type": "divider"},
            {
                "type": "actions",
                "block_id": "approval_actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "✅ 승인"},
                        "style": "primary",
                        "action_id": "approve_action",
                        "value": json.dumps({"thread_id": thread_id, "action": "APPROVE", "approval_id": approval_id}),
                    },
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "❌ 반려"},
                        "style": "danger",
                        "action_id": "reject_action",
                        "value": json.dumps({"thread_id": thread_id, "action": "REJECT", "approval_id": approval_id}),
                    },
                ],
            },
        ]

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.post(target_webhook, json={"text": f"[{task_title}] 심사 요청", "blocks": blocks})
                return {"success": res.status_code == 200, "status_code": res.status_code}
        except Exception:
            return {"success": False, "error": "Slack 전송 실패"}
