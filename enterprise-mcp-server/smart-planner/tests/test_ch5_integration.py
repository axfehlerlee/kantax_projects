# © axfehlerlee | 상업적 이용 금지. 이용하려면 권리자의 사전 허락을 받아야 합니다. 허락 요청: axfehlerlee@gmail.com
# © axfehlerlee | Synthetic tests only; no external sending or paid models.
import hashlib
import hmac
import json
import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

import httpx
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage
from main import app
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


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.local = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 12345)), base_url="http://127.0.0.1")
        self.remote = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("198.51.100.7", 12345)), base_url="http://example.test")
        self.addAsyncCleanup(self.local.aclose)
        self.addAsyncCleanup(self.remote.aclose)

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
        data = {"type":"block_actions", "actions":[{"action_id":"approve_action", "value":json.dumps({"thread_id":"synthetic", "action":"APPROVE"})}]}
        body=urlencode({"payload":json.dumps(data)}).encode()
        path="/v1/slack/interactions"
        now=str(int(time.time()))
        def signature(content, timestamp):
            return "v0="+hmac.new(b"synthetic-secret", b"v0:"+timestamp.encode()+b":"+content, hashlib.sha256).hexdigest()
        with patch.object(settings,"SLACK_SIGNING_SECRET", ""):
            self.assertEqual((await self.local.post(path,content=body)).status_code,503)
        with patch.object(settings,"SLACK_SIGNING_SECRET", "synthetic-secret"):
            self.assertEqual((await self.local.post(path,content=body)).status_code,401)
            old=str(int(time.time())-301)
            self.assertEqual((await self.local.post(path,content=body,headers={"X-Slack-Request-Timestamp":old,"X-Slack-Signature":signature(body,old)})).status_code,401)
            headers={"X-Slack-Request-Timestamp":now,"X-Slack-Signature":signature(body,now)}
            self.assertEqual((await self.local.post(path,content=body+b"&extra=1",headers=headers)).status_code,401)
            service.resume_hitl_approval.assert_not_awaited()
            response=await self.local.post(path,content=body,headers=headers)
            self.assertEqual(response.status_code,200)
            service.resume_hitl_approval.assert_awaited_once()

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
