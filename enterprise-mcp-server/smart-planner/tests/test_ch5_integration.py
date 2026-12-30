# © axfehlerlee | 상업적 이용 금지. 이용하려면 권리자의 사전 허락을 받아야 합니다. 허락 요청: axfehlerlee@gmail.com
# © axfehlerlee | Synthetic tests only; no external sending or paid models.
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

import httpx
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage
from main import app
from planner.infrastructure.slack.slack_sse_adapter import SlackSSEMCPNotificationAdapter
from planner.presentation.dependencies import provide_planner_service
from planner.domain.enums import PlanStatus
from planner.infrastructure.langgraph.nodes import _weather_risk
from shared.core.config import settings
from shared.infra.database import db_manager


class SyntheticModel:
    def with_structured_output(self, schema):
        return SimpleNamespace(invoke=lambda _: (
            schema(next_worker="FINISH", reasoning="synthetic")
            if "Marketing" in schema.__name__ else
            schema(next_division="FINISH", rationale="synthetic")
        ))

    def invoke(self, prompt):
        return AIMessage(content="Synthetic result: " + prompt.splitlines()[2].strip())


class PlannerModel:
    def bind_tools(self, _tools):
        return self
    def invoke(self, _prompt):
        return AIMessage(content="Synthetic travel plan: 100000 KRW")


async def post_signed_button(
    client, thread_id="synthetic", approval_id="fixture", action="APPROVE", *,
    user="synthetic-reviewer", action_id=None, block_id="approval_actions",
    duplicate_form=False, two_buttons=False, offset=0, tamper=False,
):
    """Slack 폼 인코딩 이후 원문 기준의 합성 서명"""
    value = {"thread_id": thread_id, "approval_id": approval_id, "action": action}
    button = {
        "type": "button",
        "block_id": block_id,
        "action_id": action_id or ("approve_action" if action == "APPROVE" else "reject_action"),
        "value": json.dumps(value),
    }
    data = {"type": "block_actions", "user": {"id": user}, "actions": [button] * (2 if two_buttons else 1)}
    body = urlencode({"payload": json.dumps(data)}).encode()
    if duplicate_form:
        body += b"&" + body
    timestamp = str(int(time.time()) + offset)
    digest = hmac.new(
        settings.SLACK_SIGNING_SECRET.encode(),
        b"v0:" + timestamp.encode() + b":" + body,
        hashlib.sha256,
    ).hexdigest()
    return await client.post(
        "/v1/slack/interactions",
        content=body + b"&extra=1" if tamper else body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Slack-Request-Timestamp": timestamp,
            "X-Slack-Signature": "v0=" + digest,
        },
    )


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.local = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 12345)), base_url="http://127.0.0.1")
        self.remote = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("198.51.100.7", 12345)), base_url="http://example.test")
        self.addAsyncCleanup(self.local.aclose)
        self.addAsyncCleanup(self.remote.aclose)

    def test_supervisor_logs_proposal_and_corrected_route(self):
        from marketing.infrastructure.langgraph import supervisor

        choice = supervisor.MarketingSupervisorDecisionSchema(
            next_worker="FINISH", reasoning="조사 완료\n기획 종료",
        )
        with patch.object(supervisor, "get_llm") as model:
            model.return_value.with_structured_output.return_value.invoke.return_value = choice
            with self.assertLogs(supervisor.logger, level="INFO") as logs:
                result = supervisor.marketing_supervisor_node(
                    {"concept_theme": "팝업", "history": []}
                )

        self.assertEqual(result["next_worker"], "trend_researcher")
        self.assertIn(
            "모델 제안: FINISH | 판단 근거: 조사 완료 기획 종료 | 다음 작업: trend_researcher",
            logs.records[-1].getMessage(),
        )

    async def test_routes_exist(self):
        paths = app.openapi()["paths"]
        self.assertIn("/v1/marketing/campaigns", paths)
        self.assertIn("/v1/business/projects", paths)
        self.assertIn("/v1/planner/plans", paths)

    async def test_remote_mutations_denied(self):
        with patch.object(settings, "PLANNER_ADMIN_TOKEN", ""):
            for path in ("/v1/marketing/campaigns", "/v1/business/projects", "/v1/planner/plans/t1/approval"):
                with self.subTest(path=path):
                    self.assertEqual((await self.remote.post(path, json={})).status_code, 403)
            self.assertEqual((await self.local.post("/v1/planner/plans/t1/approval", json={}, headers={"Origin":"https://untrusted.test"})).status_code, 403)

    async def test_token_configured_requires_token_even_locally(self):
        with patch.object(settings, "PLANNER_ADMIN_TOKEN", "synthetic-token"):
            self.assertEqual((await self.local.post("/v1/marketing/campaigns", json={})).status_code, 403)
            self.assertEqual((await self.remote.post("/v1/marketing/campaigns", json={}, headers={"X-Planner-Admin-Token":"synthetic-token"})).status_code, 422)

    async def test_signed_slack_only(self):
        service = AsyncMock()
        service.resume_hitl_approval.return_value = SimpleNamespace(status=PlanStatus.CONFIRMED)
        previous = app.dependency_overrides[provide_planner_service]
        app.dependency_overrides[provide_planner_service] = lambda: service
        self.addCleanup(app.dependency_overrides.__setitem__, provide_planner_service, previous)
        path = "/v1/slack/interactions"
        with patch.object(settings, "SLACK_SIGNING_SECRET", ""):
            self.assertEqual((await self.local.post(path, content=b"")).status_code, 503)
        with (
            patch.object(settings, "SLACK_SIGNING_SECRET", secrets.token_hex(24)),
            patch.object(settings, "SLACK_APPROVER_IDS", "synthetic-reviewer"),
        ):
            self.assertEqual((await self.local.post(path, content=b"")).status_code, 401)
            self.assertEqual((await post_signed_button(self.remote, offset=-301)).status_code, 401)
            altered = await post_signed_button(self.remote, tamper=True)
            self.assertEqual(altered.status_code, 401)
            service.resume_hitl_approval.assert_not_awaited()
            response = await post_signed_button(self.remote)
            self.assertEqual(response.status_code, 200)
            service.resume_hitl_approval.assert_awaited_once()

    async def test_slack_rejects_invalid_cards_before_workflow(self):
        service = AsyncMock()
        previous = app.dependency_overrides[provide_planner_service]
        app.dependency_overrides[provide_planner_service] = lambda: service
        self.addCleanup(app.dependency_overrides.__setitem__, provide_planner_service, previous)
        self.enterContext(patch.object(settings, "SLACK_SIGNING_SECRET", secrets.token_hex(24)))
        cases = [
            ("unauthorized", {"user": "other"}, 403),
            ("no approver configured", {"allowed": ""}, 503),
            ("mismatched button", {"action_id": "reject_action"}, 400),
            ("invalid action", {"action": "MODIFY"}, 400),
            ("unknown block", {"block_id": "other"}, 400),
            ("empty session", {"thread_id": "   "}, 400),
            ("missing card reference", {"approval_id": None}, 400),
            ("empty card reference", {"approval_id": ""}, 400),
            ("invalid session", {"thread_id": "test\x00trip"}, 400),
            ("whitespace card", {"approval_id": "   "}, 400),
            ("duplicate payload", {"duplicate_form": True}, 400),
            ("duplicate button", {"two_buttons": True}, 400),
            ("future timestamp", {"offset": 360}, 401),
        ]
        for label, args, expected in cases:
            allowed = args.pop("allowed", "synthetic-reviewer")
            with self.subTest(case=label), patch.object(settings, "SLACK_APPROVER_IDS", allowed):
                result = await post_signed_button(self.remote, **args)
                self.assertEqual(result.status_code, expected)
        service.resume_hitl_approval.assert_not_awaited()

    def test_unknown_weather_requires_review(self):
        for payload in ({"condition":"UNKNOWN","error":"unavailable","is_rainy":None},{"condition":"CLEAR","error":"unavailable","is_rainy":False}):
            msg=ToolMessage(content=json.dumps(payload),name="get_weather_mcp_tool",tool_call_id="test")
            self.assertTrue(_weather_risk({"messages":[msg],"weather_risk":False}))


@unittest.skipUnless(os.getenv("CH5_TEST_DATABASE_URL"), "isolated PostgreSQL test database not configured")
class PostgresE2ETest(unittest.IsolatedAsyncioTestCase):
    async def test_marketing_business_reuse_and_namespace(self):
        # Explicit fresh test DB; never inherit an application DB URI or model key.
        db_manager.db_url = os.environ["CH5_TEST_DATABASE_URL"]
        await db_manager.initialize()
        self.addAsyncCleanup(db_manager.close)
        model = SyntheticModel()
        transport=httpx.ASGITransport(app=app,client=("127.0.0.1",12345))
        async with httpx.AsyncClient(transport=transport,base_url="http://127.0.0.1") as client:
            with patch("marketing.infrastructure.langgraph.supervisor.get_llm",return_value=model), patch("marketing.infrastructure.langgraph.workers.get_llm",return_value=model), patch("business.infrastructure.langgraph.headquarter_supervisor.get_llm",return_value=model), patch("business.infrastructure.langgraph.subgraphs.fnb_team.get_llm",return_value=model), patch("shared.infra.observability.ObservabilityManager.get_langfuse_handler",return_value=BaseCallbackHandler()):
                for theme in ("First synthetic theme","Second synthetic theme"):
                    m=await client.post("/v1/marketing/campaigns",json={"thread_id":"ch5-demo","concept_theme":theme})
                    self.assertEqual(m.status_code,201,m.text)
                    data=m.json()["data"]
                    self.assertEqual(data["status"],"COMPLETED")
                    self.assertEqual(len(data["execution_history"]),2)
                    self.assertIn(theme,data["final_output"])
                    b=await client.post("/v1/business/projects",json={"project_id":"ch5-demo","project_vision":theme})
                    self.assertEqual(b.status_code,201,b.text)
                    self.assertEqual(b.json()["data"]["status"],"LAUNCH_READY")
                    self.assertIn(theme,b.json()["data"]["final_output"])
        async with db_manager.pool.connection() as conn:
            async with conn.cursor() as cursor:
                await cursor.execute("SELECT DISTINCT thread_id FROM checkpoints")
                ids={r["thread_id"] for r in await cursor.fetchall()}
        self.assertIn("marketing:ch5-demo",ids)
        self.assertIn("business:ch5-demo",ids)

    async def test_signed_slack_postgres_resume(self):
        """독립 DB의 실제 interrupt와 동일 카드 재개 검증"""
        db_manager.db_url = os.environ["CH5_TEST_DATABASE_URL"]
        await db_manager.initialize()
        self.addAsyncCleanup(db_manager.close)
        with ExitStack() as stack:
            stack.enter_context(patch.object(settings, "SLACK_SIGNING_SECRET", secrets.token_hex(24)))
            stack.enter_context(patch.object(settings, "SLACK_APPROVER_IDS", "synthetic-reviewer"))
            stack.enter_context(patch.object(settings, "PLANNER_ADMIN_TOKEN", ""))
            stack.enter_context(patch("planner.infrastructure.langgraph.nodes.get_llm", return_value=PlannerModel()))
            stack.enter_context(patch(
                "shared.infra.observability.ObservabilityManager.get_langfuse_handler",
                return_value=BaseCallbackHandler(),
            ))
            notify = stack.enter_context(patch.object(
                SlackSSEMCPNotificationAdapter, "send_approval_request", new_callable=AsyncMock, return_value=True,
            ))
            local = httpx.ASGITransport(app=app, client=("127.0.0.1", 12345))
            remote = httpx.ASGITransport(app=app, client=("198.51.100.7", 12345))
            async with (
                httpx.AsyncClient(transport=local, base_url="http://127.0.0.1") as api,
                httpx.AsyncClient(transport=remote, base_url="https://example.test") as slack,
            ):
                async def waiting_card():
                    tid = "test-" + uuid.uuid4().hex
                    response = await api.post("/v1/planner/plans", json={
                        "thread_id": tid, "city": "Gangneung", "max_budget": 250000, "prompt": "synthetic",
                    })
                    self.assertEqual(response.status_code, 201)
                    self.assertEqual(response.json()["data"]["status"], "WAITING_APPROVAL")
                    card = notify.await_args.kwargs
                    self.assertEqual(card["thread_id"], tid)
                    self.assertTrue(card["approval_id"])
                    return tid, card["approval_id"]

                approve, reject, race = [await waiting_card() for _ in range(3)]
                await db_manager.close()
                await db_manager.initialize()
                wrong = await post_signed_button(slack, reject[0], approve[1])
                self.assertEqual(wrong.status_code, 400)
                for card, action, expected in [(approve, "APPROVE", "CONFIRMED"), (reject, "REJECT", "REJECTED")]:
                    response = await post_signed_button(slack, *card, action)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(expected, response.json()["text"])
                    self.assertEqual((await post_signed_button(slack, *card, action)).status_code, 400)
                    self.assertEqual((await api.post(
                        f"/v1/planner/plans/{card[0]}/approval", json={"action": "APPROVE"},
                    )).status_code, 400)
                revised = await waiting_card()
                updated = await api.post(
                    f"/v1/planner/plans/{revised[0]}/approval",
                    json={"action": "MODIFY", "comment": "synthetic review"},
                )
                self.assertEqual(updated.status_code, 200)
                self.assertEqual(updated.json()["data"]["status"], "WAITING_APPROVAL")
                self.assertEqual((await post_signed_button(slack, *revised)).status_code, 400)
                current = await api.post(
                    f"/v1/planner/plans/{revised[0]}/approval", json={"action": "REJECT"},
                )
                self.assertEqual(current.json()["data"]["status"], "REJECTED")
                replies = await asyncio.gather(
                    post_signed_button(slack, *race, "APPROVE"),
                    post_signed_button(slack, *race, "REJECT"),
                )
                self.assertEqual(sorted(r.status_code for r in replies), [200, 400])
                self.assertEqual(notify.await_count, 4)

    async def test_planner_approval_persisted_and_duplicate_rejected(self):
        db_manager.db_url = os.environ["CH5_TEST_DATABASE_URL"]
        await db_manager.initialize()
        self.addAsyncCleanup(db_manager.close)
        transport=httpx.ASGITransport(app=app,client=("127.0.0.1",12345))
        async with httpx.AsyncClient(transport=transport,base_url="http://127.0.0.1") as client:
            with patch("planner.infrastructure.langgraph.nodes.get_llm",return_value=PlannerModel()), patch("shared.infra.observability.ObservabilityManager.get_langfuse_handler",return_value=BaseCallbackHandler()), patch("planner.infrastructure.slack.slack_sse_adapter.SlackSSEMCPNotificationAdapter.send_approval_request",new_callable=AsyncMock,return_value=True) as notify:
                response=await client.post("/v1/planner/plans",json={"thread_id":"ch5-planner-synthetic","city":"Gangneung","max_budget":250000,"prompt":"synthetic"})
                self.assertEqual(response.status_code,201,response.text)
                self.assertEqual(response.json()["data"]["status"],"WAITING_APPROVAL")
                notify.assert_awaited_once()
                # New engine/checkpointer connection after the pool is closed and re-opened.
                await db_manager.close()
                await db_manager.initialize()
                approved=await client.post("/v1/planner/plans/ch5-planner-synthetic/approval",json={"action":"APPROVE"})
                self.assertEqual(approved.status_code,200,approved.text)
                self.assertEqual(approved.json()["data"]["status"],"CONFIRMED")
                duplicate=await client.post("/v1/planner/plans/ch5-planner-synthetic/approval",json={"action":"APPROVE"})
                self.assertEqual(duplicate.status_code,400,duplicate.text)
