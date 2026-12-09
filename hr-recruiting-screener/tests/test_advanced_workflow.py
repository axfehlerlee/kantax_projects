import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.adapters.memory.tracer import MemoryTracer
from hr_screener.application.screening import arun_screening, run_screening
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.config import (
    get_database_url,
    load_dotenv_file,
    load_json,
)
from hr_screener.infrastructure.entrypoints.web import (
    DEFAULT_DEMO_KEYS,
    build_async_web_app,
)
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.graph.document_subgraph import build_document_subgraph
from hr_screener.infrastructure.graph.workflow import build_graph
from tests.test_notion import FakeNotion

PROJECT_ROOT = Path(__file__).parent.parent
FIXTURES = PROJECT_ROOT / "fixtures"
DEMO_HDR = {"X-API-Key": DEFAULT_DEMO_KEYS["kant-hr"]}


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


def test_graph_with_notion_auto_publishes_and_populates_notion_url(candidate, bands):
    store = MemoryRunStore()
    notion = FakeNotion()
    tracer = MemoryTracer()
    tid = str(uuid.uuid4())
    graph = build_graph(
        candidate,
        bands,
        checkpointer=InMemorySaver(),
        tracer=tracer,
        notion_client=notion,
        run_store=store,
    )

    card = run_screening(graph, candidate, tid, store, tracer=tracer, owner="kant-hr")
    assert notion.create_calls == 1
    assert card["notion_url"] == f"https://notion.example/{tid}:1"
    row = store.load(tid)
    assert row["status"] == "completed"
    assert row["current_stage"] == "publish_notion"
    assert row["dossier"]["notion_url"] == card["notion_url"]
    assert "publish-notion-card" in [
        o["name"] for o in tracer.observations if o["as_type"] == "tool"
    ]


# ---------- 비동기 실행(arun_screening) + FastAPI lifespan ----------


@pytest.mark.anyio
async def test_arun_screening_executes_full_async_pipeline_with_auto_publish(
    candidate, bands
):
    store = MemoryRunStore()
    notion = FakeNotion()
    tid = str(uuid.uuid4())
    graph = build_graph(
        candidate,
        bands,
        checkpointer=InMemorySaver(),
        notion_client=notion,
        run_store=store,
    )
    card = await arun_screening(graph, candidate, tid, store, owner="kant-hr")
    assert card["decision"]["final_decision"] == "조건부합격"
    assert card["notion_url"] == f"https://notion.example/{tid}:1"
    assert notion.create_calls == 1


def test_async_web_app_lifespan_screens_and_auto_publishes():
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


def test_async_web_app_with_real_async_postgres_saver():
    load_dotenv_file(PROJECT_ROOT / ".env")
    db_url = get_database_url()
    if not db_url:
        pytest.skip("HR_SCREENER_DATABASE_URL 미설정")

    import psycopg

    try:
        with psycopg.connect(db_url, connect_timeout=2):
            pass
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL 연결 불가: {type(exc).__name__}")

    notion = FakeNotion()
    app = build_async_web_app(database_url=db_url, notion_client=notion)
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
            assert data["dossier"]["notion_url"] == f"https://notion.example/{tid}:1"
            assert app.state.checkpointer.__class__.__name__ == "AsyncPostgresSaver"
        finally:
            if getattr(app.state, "run_store", None) is not None:
                app.state.run_store.delete(tid)
