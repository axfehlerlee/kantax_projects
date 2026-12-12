import json
import uuid
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.agents.cli_provider import CliAgentProvider
from hr_screener.adapters.memory.prompt_store import MemoryPromptStore
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.adapters.memory.tracer import MemoryTracer
from hr_screener.application.prompts import PromptSession, seed_default_prompts
from hr_screener.application.publishing import publish_card
from hr_screener.application.screening import run_screening
from hr_screener.infrastructure.clients.langfuse_tracer import langfuse_mask
from hr_screener.infrastructure.config import load_json
from hr_screener.adapters.agents.demo_runner import demo_runner
from hr_screener.infrastructure.graph.workflow import build_graph
from tests.test_notion import FakeNotion

FIXTURES = Path(__file__).parent.parent / "fixtures"


def test_memory_tracer_captures_root_generations_tools_scores_and_masks_pii():
    bands = load_json(FIXTURES / "salary_bands.json")
    rubrics = load_json(FIXTURES / "role_rubrics.json")
    candidate = load_json(FIXTURES / "candidate_backend.json")
    candidate["resume_facts"][0][
        "statement"
    ] = "좌석 예약 API를 구현했다 (연락처: leak@example.com, 010-5555-6666)"

    prompt_store = MemoryPromptStore()
    seed_default_prompts(prompt_store, "backend")
    session = PromptSession(prompt_store, "backend")
    tracer = MemoryTracer()
    provider = CliAgentProvider(
        runner=demo_runner, prompt_session=session, rubrics=rubrics, tracer=tracer
    )
    graph = build_graph(
        candidate,
        bands,
        checkpointer=InMemorySaver(),
        agent_provider=provider,
        tracer=tracer,
    )

    store = MemoryRunStore()
    tid = str(uuid.uuid4())
    card = run_screening(graph, candidate, tid, store, tracer=tracer, owner="kant-hr")
    publish_card(card, tid, FakeNotion(), store, tracer=tracer)

    # 1) 루트 트레이스: agent 타입, 세션·사용자·태그·입출력 설정
    assert len(tracer.traces) == 1
    root = tracer.traces[0]
    assert root["name"] == "screen-candidate"
    assert root["as_type"] == "agent"
    assert root["session_id"] == tid
    assert root["user_id"] == "kant-hr"
    assert "feature:recruiting-screener" in root["tags"]
    assert "role:backend" in root["tags"]
    assert root["output"]["final_decision"] == "조건부합격"

    # 2) 관측 타입과 저카디널리티 이름 검증 (모델명·회차 번호가 이름에 섞이지 않음)
    gens = [o for o in tracer.observations if o["as_type"] == "generation"]
    tools = [o for o in tracer.observations if o["as_type"] == "tool"]
    assert {g["name"] for g in gens} == {
        "generate-tech-opinion",
        "generate-hr-opinion",
        "generate-peer-debate",
    }
    assert {g["model"] for g in gens} == {None}
    assert {g["metadata"]["participant"] for g in gens} == {
        "codex",
        "claude_code",
        "gemini",
    }
    assert all(g["metadata"]["model_reported"] is False for g in gens)
    assert all(g["prompt_version"] == 1 and g["prompt_name"] for g in gens)
    assert [t["name"] for t in tools] == ["check-salary-band", "publish-notion-card"]

    # 3) 스코어 기록 검증
    score_names = {s["name"] for s in tracer.scores}
    assert {
        "consensus_reached",
        "reconciliation_attempts",
        "final_decision",
        "tech_avg_score",
        "hr_avg_score",
    } <= score_names

    # 4) 민감정보 마스킹 검증
    serialized = json.dumps(
        {"traces": tracer.traces, "obs": tracer.observations}, ensure_ascii=False
    )
    assert "leak@example.com" not in serialized
    assert "010-5555-6666" not in serialized


def test_langfuse_mask_matches_sdk_keyword_protocol():
    masked = langfuse_mask(
        data={"nested": ["이메일 a@b.com", "전화 010-1234-5678", "주민 900101-1234567"]}
    )
    assert masked == {
        "nested": ["이메일 [이메일]", "전화 [전화번호]", "주민 [주민번호]"]
    }
