from tests.test_api import approve
from hr_screener.application.human_review import review_run
import asyncio
import uuid
from contextlib import aclosing
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.agents.demo_runner import demo_runner
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.adapters.memory.tracer import MemoryTracer
from hr_screener.application.screening import arun_screening, run_screening
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.config import (
    load_json,
)
from hr_screener.infrastructure.entrypoints.web import (
    DEFAULT_DEMO_KEYS,
    build_async_web_app,
    make_agent_provider,
)
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.graph.document_subgraph import build_document_subgraph
from hr_screener.infrastructure.graph.workflow import build_graph
from hr_screener.infrastructure.persistence.async_checkpointer import (
    AsyncRuntime,
    create_async_lifespan,
)
from tests.test_notion import FakeNotion

PROJECT_ROOT = Path(__file__).parent.parent
FIXTURES = PROJECT_ROOT / "fixtures"
DEMO_HDR = {"X-API-Key": DEFAULT_DEMO_KEYS["kant-hr"]}


class PausedScreeningGraph:
    """최초 조회·실행·최종 조회의 취소 경계 검사용 그래프."""

    def __init__(self, graph, phase):
        self.graph = graph
        self.phase = phase
        self.lookups = 0
        self.reached = asyncio.Event()

    async def aget_state(self, *args, **kwargs):
        self.lookups += 1
        target = {"initial": 1, "final": 2}.get(self.phase)
        if self.lookups == target:
            self.reached.set()
            await asyncio.Event().wait()
        return await self.graph.aget_state(*args, **kwargs)

    async def astream(self, *args, **kwargs):
        async with aclosing(self.graph.astream(*args, **kwargs)) as stream:
            async for chunk in stream:
                yield chunk
                if self.phase == "stream":
                    self.reached.set()
                    await asyncio.Event().wait()


@pytest.mark.parametrize("phase", ["initial", "stream", "final"])
@pytest.mark.parametrize("backend", ["memory", "postgres"])
def test_cancelled_screening_resumes_without_losing_audit(
    candidate, bands, phase, backend, request
):
    database_url = (
        request.getfixturevalue("test_database_url") if backend == "postgres" else ""
    )
    rubrics = load_json(FIXTURES / "role_rubrics.json")
    opinion_calls = []

    def runner(participant, prompt):
        if "토론이다" not in prompt:
            opinion_calls.append(participant)
        return demo_runner(participant, prompt)

    async def scenario():
        runtime = AsyncRuntime()
        async with create_async_lifespan(database_url, runtime)(FastAPI()):
            store = runtime.store
            tid = str(uuid.uuid4())
            store.claim(tid, "fixture", "synthetic-input", "backend")
            tracer = MemoryTracer()

            def graph():
                return build_graph(
                    candidate,
                    bands,
                    checkpointer=runtime.checkpointer,
                    agent_provider=make_agent_provider(
                        rubrics, runner=runner, tracer=tracer
                    ),
                    tracer=tracer,
                )

            paused = PausedScreeningGraph(graph(), phase)
            task = asyncio.create_task(
                arun_screening(paused, candidate, tid, store, tracer)
            )
            try:
                await asyncio.wait_for(paused.reached.wait(), timeout=5)
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(task, timeout=0.02)
            finally:
                if not task.done():
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task

            row = store.load(tid)
            assert row["status"] == "failed"
            assert row["last_error"].startswith("CancelledError:")
            assert row["owner"] == "fixture"
            assert row["input_hash"] == "synthetic-input"
            assert len(opinion_calls) == (5 if phase == "final" else 0)

            card = await arun_screening(graph(), candidate, tid, store, tracer)
            assert store.load(tid)["status"] == "completed"
            assert store.load(tid)["dossier"] == card
            assert len(opinion_calls) == 5
            assert len(card["interview_questions"]) == 3
            assert card["audit"]["mode"] == "demo"
            assert card["audit"]["questions_by"] == "rules"
            assert card["audit"]["prompt_versions"] == {
                "tech_opinion": 1,
                "hr_opinion": 1,
                "peer_debate": 1,
            }
            if phase != "final":
                assert card["audit"]["trace_id"] == tracer.traces[-1]["trace_id"]
            if phase == "stream":
                assert card["audit"]["resumed"] is True

            baseline = await arun_screening(
                build_graph(
                    candidate,
                    bands,
                    checkpointer=InMemorySaver(),
                    agent_provider=make_agent_provider(rubrics),
                ),
                candidate,
                str(uuid.uuid4()),
                MemoryRunStore(),
            )
            assert {k: v for k, v in card.items() if k != "audit"} == {
                k: v for k, v in baseline.items() if k != "audit"
            }

    asyncio.run(scenario())


def test_cancelled_initial_lookup_uses_normalized_thread_id(candidate, bands):
    async def scenario():
        store = MemoryRunStore()
        tid = "a1111111-aaaa-4111-8111-111111111111"
        store.claim(tid, "fixture", "synthetic-input")
        paused = PausedScreeningGraph(
            build_graph(candidate, bands, checkpointer=InMemorySaver()), "initial"
        )
        task = asyncio.create_task(
            arun_screening(paused, candidate, tid.upper(), store)
        )
        try:
            await asyncio.wait_for(paused.reached.wait(), timeout=5)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert store.load(tid)["status"] == "failed"
        assert store.load(tid.upper()) is None

    asyncio.run(scenario())


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


# ---------- 계층형 서류 검증 서브그래프 ----------


def test_document_subgraph_follows_hierarchical_lead_worker_order(candidate, bands):
    salary_calls = []

    def fake_lookup(role, years, expected):
        salary_calls.append((role, years, expected))
        return {"status": "초과", "cap": 60_000_000, "policy_version": "mcp-v1"}

    tracer = MemoryTracer()
    sub = build_document_subgraph(
        candidate,
        bands,
        salary_lookup=fake_lookup,
        tracer=tracer,
        document_source=LocalDocumentSource(FIXTURES),
        resume_file="resume_backend.pdf",
        pdf_extractor=extract_pages,
    )
    seq = []
    final_out = None
    for chunk in sub.stream(make_initial_state(candidate), stream_mode="updates"):
        seq.extend(chunk.keys())
        if "verify_documents" in chunk:
            final_out = chunk["verify_documents"]

    assert seq == [
        "document_lead",
        "parse_resume_facts",
        "document_lead",
        "verify_salary_band",
        "document_lead",
        "verify_documents",
    ]
    assert len(salary_calls) == 1
    assert final_out is not None
    facts = final_out["resume_facts"]
    assert facts["document"]["name"] == "resume_backend.pdf"
    assert facts["facts"][0]["verified"] is True
    assert facts["facts"][0]["evidence"][0]["page"] == 2
    assert facts["salary_check"]["status"] == "초과"
    assert [o["name"] for o in tracer.observations if o["as_type"] == "tool"] == [
        "extract-resume-facts",
        "check-salary-band",
    ]


# ---------- 그래프 끝단 publish_notion 자동 발행 ----------


def test_graph_requires_review_before_notion_publication(candidate, bands):
    store = MemoryRunStore()
    notion = FakeNotion()
    tracer = MemoryTracer()
    tid = str(uuid.uuid4())
    store.claim(tid, "kant-hr", "synthetic-input")
    graph = build_graph(
        candidate,
        bands,
        checkpointer=InMemorySaver(),
        tracer=tracer,
    )

    card = run_screening(graph, candidate, tid, store, tracer=tracer, owner="kant-hr")
    assert notion.create_calls == 0
    review_run(tid, store, "kant-hr", "approve", 0, confirmed=True, client=notion)
    card = store.load(tid)["dossier"]
    assert notion.create_calls == 1
    assert card["notion_url"] == f"https://notion.example/{tid}:1"
    row = store.load(tid)
    assert row["status"] == "completed"
    assert row["current_stage"] == "compose_card"
    assert row["dossier"]["notion_url"] == card["notion_url"]
    assert "publish-notion-card" not in [
        o["name"] for o in tracer.observations if o["as_type"] == "tool"
    ]


# ---------- 비동기 실행(arun_screening) + FastAPI lifespan ----------


@pytest.mark.anyio
async def test_arun_screening_executes_full_async_pipeline_with_hr_review(
    candidate, bands
):
    store = MemoryRunStore()
    notion = FakeNotion()
    tid = str(uuid.uuid4())
    store.claim(tid, "kant-hr", "synthetic-input")
    graph = build_graph(
        candidate,
        bands,
        checkpointer=InMemorySaver(),
    )
    card = await arun_screening(graph, candidate, tid, store, owner="kant-hr")
    assert card["decision"]["final_decision"] == "조건부합격"
    assert card["notion_url"] is None
    review_run(tid, store, "kant-hr", "approve", 0, confirmed=True, client=notion)
    card = store.load(tid)["dossier"]
    assert card["notion_url"] == f"https://notion.example/{tid}:1"
    assert notion.create_calls == 1


def test_async_web_app_lifespan_screens_then_publishes_after_review():
    notion = FakeNotion()
    app = build_async_web_app(database_url="", notion_client=notion)
    tid = str(uuid.uuid4())
    payload = {
        "thread_id": tid,
        "application_file": "candidate_backend.json",
        "resume_file": "resume_backend.pdf",
    }

    with TestClient(app) as client:
        first = client.post("/v1/candidate/screen", json=payload, headers=DEMO_HDR)
        assert first.status_code == 200
        body = first.json()
        assert body["status"] == "completed"
        assert body["dossier"]["decision"]["final_decision"] == "조건부합격"
        assert body["dossier"]["notion_url"] is None
        assert notion.create_calls == 0
        approve(client, tid, DEMO_HDR)
        body = client.get(f"/v1/candidate/{tid}/dossier", headers=DEMO_HDR).json()
        assert body["dossier"]["notion_url"] == f"https://notion.example/{tid}:1"
        assert notion.create_calls == 1

        # 동일 요청 재전송: 중복 발행 없이 완료 결과 반환
        second = client.post("/v1/candidate/screen", json=payload, headers=DEMO_HDR)
        assert second.status_code == 200
        assert notion.create_calls == 1

        # GET dossier 조회와 브리핑 화면 일치 확인
        dossier = client.get(f"/v1/candidate/{tid}/dossier", headers=DEMO_HDR)
        assert dossier.status_code == 200
        assert dossier.json()["dossier"]["notion_url"] == body["dossier"]["notion_url"]
        view = client.get(f"/view/{tid}", headers=DEMO_HDR)
        assert view.status_code == 200
        assert "Notion 카드 열기" in view.text


def test_async_web_app_with_real_async_postgres_saver(test_database_url):
    notion = FakeNotion()
    app = build_async_web_app(
        database_url=test_database_url, notion_client=notion, api_keys=DEFAULT_DEMO_KEYS
    )
    tid = str(uuid.uuid4())
    payload = {
        "thread_id": tid,
        "application_file": "candidate_backend.json",
        "resume_file": "resume_backend.pdf",
    }

    with TestClient(app) as client:
        try:
            resp = client.post("/v1/candidate/screen", json=payload, headers=DEMO_HDR)
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "completed"
            assert data["dossier"]["notion_url"] is None
            approve(client, tid, DEMO_HDR)
            data = client.get(f"/v1/candidate/{tid}/dossier", headers=DEMO_HDR).json()
            assert data["dossier"]["notion_url"] == f"https://notion.example/{tid}:1"
            assert app.state.checkpointer.__class__.__name__ == "AsyncPostgresSaver"
        finally:
            if getattr(app.state, "run_store", None) is not None:
                app.state.run_store.delete(tid)
