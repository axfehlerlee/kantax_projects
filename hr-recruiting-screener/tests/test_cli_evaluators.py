import asyncio
import json
import subprocess
import threading
import uuid
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.agents.demo_runner import (
    demo_runner,
    SALARY_CONDITION,
)
from hr_screener.adapters.http.api import create_app
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.adapters.memory.tracer import MemoryTracer
from hr_screener.application.publishing import build_notion_payload
from hr_screener.domain import card as domain_card
from hr_screener.domain import drafting
from hr_screener.domain import review as domain_review
from hr_screener.domain.drafting import assemble_questions, build_proposal
from hr_screener.domain.errors import AgentCallError
from hr_screener.infrastructure.clients import cli_runner, gemini_api
from hr_screener.infrastructure.clients.cli_runner import (
    CODEX_DISABLED_FEATURES,
    build_command,
    run_cli,
)
from hr_screener.infrastructure.entrypoints import web


def _disabled(command):
    return {command[i + 1] for i, arg in enumerate(command) if arg == "--disable"}


# ---------- 도구 차단 ----------
def test_codex_cannot_run_commands_or_load_user_extensions():
    command, _ = build_command("codex", "p")
    assert {"shell_tool", "unified_exec", "view_image", "apps", "plugins"} <= _disabled(
        command
    )
    assert _disabled(command) == set(CODEX_DISABLED_FEATURES)
    assert "--ignore-user-config" in command
    assert 'web_search="disabled"' in command
    assert command[-1] == "-"


def test_claude_loads_no_tools_mcp_or_user_settings():
    command, _ = build_command("claude_code", "p")
    assert command[command.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in command
    assert "--safe-mode" in command
    assert command[command.index("--setting-sources") + 1] == ""


# ---------- Gemini API ----------
def _no_subprocess(monkeypatch):
    monkeypatch.setattr(
        cli_runner.subprocess, "run", lambda *a, **k: pytest.fail("실행되면 안 됨")
    )


def _fake_post(monkeypatch, response):
    seen = {}

    def stream(method, url, **kwargs):
        seen.update(kwargs, url=url)
        if isinstance(response, Exception):
            raise response
        return nullcontext(response)

    monkeypatch.setenv("GEMINI_API_KEY", "k-synthetic")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setattr(gemini_api.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(gemini_api.httpx, "stream", stream)
    return seen


def test_gemini_calls_api_without_tools_or_subprocess(monkeypatch):
    _no_subprocess(monkeypatch)
    parts = [{"text": "생각", "thought": True}, {"text": "결과"}]
    seen = _fake_post(
        monkeypatch,
        httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]}),
    )
    assert run_cli("gemini", "프롬프트", timeout=7).text == "결과"
    assert seen["url"].endswith("/gemini-flash-latest:generateContent")
    assert "k-synthetic" not in seen["url"]
    assert seen["headers"] == {"x-goog-api-key": "k-synthetic"}
    assert list(seen["json"]) == ["contents"]  # tools 선언 없음
    assert 6 < seen["timeout"] <= 7


@pytest.mark.parametrize(
    "response, kind",
    [
        (httpx.Response(429, json={"error": "k-synthetic"}), "http_error"),
        (httpx.Response(200, json={"candidates": []}), "empty_response"),
        (httpx.ReadTimeout("slow"), "timeout"),
        (httpx.ConnectError("down"), "connection"),
    ],
    ids=["quota", "no-candidate", "timeout", "network"],
)
def test_gemini_failures_are_agent_errors_without_secrets(monkeypatch, response, kind):
    _fake_post(monkeypatch, response)
    with pytest.raises(AgentCallError) as caught:
        run_cli("gemini", "p")
    assert caught.value.kind == kind
    assert "k-synthetic" not in str(caught.value)


def test_gemini_without_key_is_not_called(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(
        gemini_api.httpx, "stream", lambda *a, **k: pytest.fail("호출되면 안 됨")
    )
    with pytest.raises(AgentCallError) as caught:
        run_cli("gemini", "p")
    assert caught.value.kind == "not_configured"


def test_child_runs_in_empty_dir_without_app_secrets(monkeypatch):
    for name in (
        "LANGFUSE_SECRET_KEY",
        "HR_SCREENER_API_KEYS",
        "DATABASE_URL",
        "GEMINI_API_KEY",
    ):
        monkeypatch.setenv(name, "secret")
    monkeypatch.setenv("OPENAI_API_KEY", "cli-auth")
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs)
        seen["files"] = list(Path(kwargs["cwd"]).iterdir())
        return subprocess.CompletedProcess(
            command,
            0,
            stdout="\n".join(
                (
                    json.dumps(
                        {
                            "type": "item.completed",
                            "item": {"type": "agent_message", "text": "ok"},
                        }
                    ),
                    json.dumps({"type": "turn.completed"}),
                )
            ),
            stderr="",
        )

    monkeypatch.setattr(cli_runner.subprocess, "run", fake_run)
    assert run_cli("codex", "p").text == "ok"
    assert seen["files"] == []
    assert not Path(seen["cwd"]).exists()
    assert seen["env"]["OPENAI_API_KEY"] == "cli-auth"
    assert "secret" not in seen["env"].values()


# ---------- 실행기 선택 ----------
# 웹 모듈의 shutil만 대체 (전역 shutil.which를 바꾸면 PDF 라이브러리까지 영향받음)
def _fake_which(monkeypatch, which):
    monkeypatch.setattr(web, "shutil", SimpleNamespace(which=which))


def test_demo_evaluator_is_the_default(monkeypatch):
    monkeypatch.delenv(web.EVALUATOR_ENV, raising=False)
    assert web.create_evaluator() == (demo_runner, 1, 120.0, False, "demo")


def test_cli_evaluator_requires_installed_tools(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
    _fake_which(monkeypatch, lambda name: None)
    with pytest.raises(ValueError, match="codex"):
        web.create_evaluator()


def test_cli_evaluator_requires_gemini_key(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    _fake_which(monkeypatch, lambda name: f"/bin/{name}")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        web.create_evaluator()


def test_unknown_evaluator_is_rejected(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "gpt")
    with pytest.raises(ValueError):
        web.create_evaluator()


def test_new_screening_uses_cli_while_seeded_demo_does_not(monkeypatch):
    calls = []

    def fake_cli(participant, prompt):
        calls.append(participant)
        raise AgentCallError("timeout", participant)

    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
    monkeypatch.setenv("GEMINI_API_KEY", "k-synthetic")
    _fake_which(monkeypatch, lambda name: f"/bin/{name}")
    monkeypatch.setattr(web, "run_cli", fake_cli)
    client = TestClient(web.build_web_app(api_keys={"owner": "k"}))
    assert calls == []  # 시작 시 합성 지원자는 대역으로 처리

    response = client.post(
        "/v1/candidate/screen",
        headers={"x-api-key": "k"},
        json={
            "thread_id": "44444444-4444-4444-8444-444444444444",
            "application_file": "candidate_backend.json",
            "resume_file": "resume_backend.pdf",
        },
    )
    assert response.status_code == 200
    assert {"codex", "claude_code", "gemini"} <= set(calls)
    assert "평가 미완료" in response.text  # 모든 호출 실패는 합격으로 세지 않음


# ---------- 재시도 ----------
def _sequence_post(monkeypatch, *responses):
    queue, calls = list(responses), []

    def stream(method, url, **kwargs):
        calls.append(url)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return nullcontext(item)

    monkeypatch.setenv("GEMINI_API_KEY", "k-synthetic")
    monkeypatch.setattr(gemini_api.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(gemini_api.httpx, "stream", stream)
    return calls


OK = httpx.Response(
    200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
)


@pytest.mark.parametrize(
    "first", [httpx.Response(503), httpx.ConnectError("down")], ids=["503", "network"]
)
def test_gemini_retries_transient_failure_once(monkeypatch, first):
    calls = _sequence_post(monkeypatch, first, OK)
    assert run_cli("gemini", "p").text == "ok"
    assert len(calls) == 2


@pytest.mark.parametrize(
    "responses, expected_calls",
    [
        ((httpx.Response(401),), 1),
        ((httpx.ReadTimeout("slow"),), 1),
        ((httpx.Response(429), httpx.Response(429)), 2),
    ],
    ids=["bad-key", "timeout", "still-limited"],
)
def test_gemini_does_not_keep_retrying(monkeypatch, responses, expected_calls):
    calls = _sequence_post(monkeypatch, *responses)
    with pytest.raises(AgentCallError):
        run_cli("gemini", "p")
    assert len(calls) == expected_calls


# ---------- 동시 호출 ----------
def _screen(
    runner,
    max_workers,
    generates_text=False,
    tracer=None,
    asynchronous=False,
    mode="demo",
    store=None,
    thread_id=None,
    saver=None,
):
    from hr_screener.application.screening import arun_screening, run_screening
    from hr_screener.infrastructure.config import load_json
    from hr_screener.infrastructure.graph.workflow import build_graph

    fixtures = Path(__file__).parent.parent / "fixtures"
    candidate = load_json(fixtures / "candidate_backend.json")
    provider = web.make_agent_provider(
        load_json(fixtures / "role_rubrics.json"),
        runner=runner,
        max_workers=max_workers,
        generates_text=generates_text,
        mode=mode,
    )
    graph = build_graph(
        candidate,
        load_json(fixtures / "salary_bands.json"),
        checkpointer=saver or InMemorySaver(),
        agent_provider=provider,
    )
    tid = str(uuid.uuid4())
    args = (graph, candidate, thread_id or tid, store or MemoryRunStore())
    if asynchronous:
        return asyncio.run(arun_screening(*args, tracer=tracer, owner="o"))
    return run_screening(*args, tracer=tracer, owner="o")


def test_evaluators_run_together_and_keep_order():
    # 실무 3명과 HR 2명이 같은 순간에 호출되지 않으면 장벽이 풀리지 않음
    barrier = threading.Barrier(5, timeout=10)
    lock, seen = threading.Lock(), []

    def runner(participant, prompt):
        with lock:
            seen.append(participant)
            first_round = len(seen) <= 5
        if first_round:
            barrier.wait()
        return demo_runner(participant, prompt)

    card = _screen(runner, max_workers=3)
    assert [o["participant"] for o in card["tech_review"]["opinions"]] == [
        "codex",
        "claude_code",
        "gemini",
    ]
    assert all(o["status"] == "ok" for o in card["tech_review"]["opinions"])
    assert card["decision"] == _screen(demo_runner, 1)["decision"]


def test_cli_settings_run_three_at_once_and_wait_longer(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
    monkeypatch.setenv("GEMINI_API_KEY", "k-synthetic")
    _fake_which(monkeypatch, lambda name: f"/bin/{name}")
    assert web.create_evaluator() == (web.run_cli, 3, 600.0, True, "cli")


def test_gemini_stops_a_slow_body_at_the_deadline(monkeypatch):
    clock = iter([0.0, 0.0, 0.0, 5.0, 99.0, 99.0])
    monkeypatch.setattr(gemini_api.time, "monotonic", lambda: next(clock))
    slow = httpx.Response(200, content=iter([b"{", b"}"]))
    calls = _sequence_post(monkeypatch, slow)
    with pytest.raises(AgentCallError) as caught:
        run_cli("gemini", "p", timeout=10)
    assert caught.value.kind == "timeout"
    assert len(calls) == 1


def test_gemini_blank_text_is_an_empty_response(monkeypatch):
    parts = [{"text": "  "}]
    _sequence_post(
        monkeypatch,
        httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]}),
    )
    with pytest.raises(AgentCallError) as caught:
        run_cli("gemini", "p")
    assert caught.value.kind == "empty_response"


# ---------- 조정안·면접 질문 AI 작성 ----------
RECONCILE_MARK, QUESTION_MARK = "합의 조정자", "면접 가이드 작성자"
SALARY = SALARY_CONDITION
PICK = json.dumps({"selected_conditions": [SALARY]}, ensure_ascii=False)
BODIES = [
    "맡은 범위와 설계 결정을 설명해 주세요.",
    "협의할 수 있는 범위를 말씀해 주세요.",
    "협업하며 의견이 갈렸던 경험이 있나요?",
]


def _drafts(*pairs):
    return [{"basis": basis, "question": body} for basis, body in pairs]


def _good_questions():
    return json.dumps(
        {"interview_questions": _drafts(*zip(("f1", "salary", "work"), BODIES))},
        ensure_ascii=False,
    )


def _writing_runner(proposal_reply, question_reply, calls):
    def runner(participant, prompt):
        if RECONCILE_MARK in prompt:
            reply, kind = proposal_reply, "reconcile"
        elif QUESTION_MARK in prompt:
            reply, kind = question_reply, "questions"
        else:
            return demo_runner(participant, prompt)
        calls.append((kind, participant))
        if isinstance(reply, Exception):
            raise reply
        return reply

    return runner


def test_ai_writes_proposal_and_questions_without_changing_the_decision():
    calls = []
    card = _screen(
        _writing_runner(PICK, _good_questions(), calls), 1, generates_text=True
    )
    first, second, third = card["interview_questions"]
    assert "원문 근거를 찾지 못했습니다" in first and BODIES[0] in first
    assert "사내 상한 60,000,000원" in second and BODIES[1] in second
    assert third == BODIES[2]
    assert f"[조정 1회] 조정안: {SALARY}" in card["reconciliation"]["reasons"]
    assert {participant for _, participant in calls} == {"claude_code"}
    assert calls[-1][0] == "questions"
    assert card["decision"]["final_decision"] == "조건부합격"


@pytest.mark.parametrize(
    "reply",
    [
        "JSON 아님",
        json.dumps({"selected_conditions": ["새로 만든 조건"]}, ensure_ascii=False),
        AgentCallError("timeout", "synthetic"),
        RuntimeError("synthetic"),
    ],
)
def test_unusable_ai_reply_falls_back_to_rules(reply):
    card = _screen(_writing_runner(reply, reply, []), 1, generates_text=True)
    rules = _screen(demo_runner, 1)
    assert card["interview_questions"] == rules["interview_questions"]
    assert card["reconciliation"]["reasons"] == rules["reconciliation"]["reasons"]


def test_demo_mode_never_asks_ai_to_write():
    calls = []
    _screen(_writing_runner("", "", calls), 1)
    assert calls == []


@pytest.mark.parametrize("decision", ["불합격", "평가 미완료"])
def test_no_drafting_call_for_non_interview_candidates(decision):
    provider = web.make_agent_provider(
        {}, runner=lambda *a: pytest.fail("호출되면 안 됨"), generates_text=True
    )
    assert provider.draft_questions({"final_decision": decision}) is None


def test_proposal_is_built_only_from_existing_conditions():
    conditions = ["가 확인", "나 확인"]
    assert build_proposal(conditions, ["나  확인", "가 확인"]) == "나 확인 / 가 확인"
    for selected in ([], ["다 확인"], ["가 확인"] * 4, "가 확인"):
        with pytest.raises(ValueError):
            build_proposal(conditions, selected)


BASES = [
    {"basis": "f1", "kind": "fact", "lead": "좌석 예약 API 구현 (r 2쪽).", "text": ""},
    {"basis": "f2", "kind": "unverified", "lead": "Kafka 운영 미확인.", "text": ""},
    {"basis": "salary", "kind": "salary_over", "lead": "연봉 상한 초과.", "text": ""},
    {"basis": "work", "kind": "general", "lead": "", "text": ""},
]
GOOD = [("f1", BODIES[0]), ("f2", "직접 해 본 일이 있나요?"), ("salary", BODIES[1])]


def _replaced(index, pair):
    return _drafts(*(pair if i == index else p for i, p in enumerate(GOOD)))


def test_grounded_questions_keep_the_code_written_lead():
    questions = assemble_questions(BASES, _drafts(*GOOD))
    assert questions[1] == "Kafka 운영 미확인. 직접 해 본 일이 있나요?"


@pytest.mark.parametrize(
    "drafts",
    [
        _drafts(*GOOD[:2]),
        _replaced(2, ("f9", "질문")),
        _replaced(2, ("f1", "다른 질문입니다.")),
        _replaced(0, ("work", BODIES[2])),
        _replaced(1, ("work", BODIES[2])),
        _replaced(2, ("work", BODIES[2])),
        _replaced(0, ("f1", "Kubernetes 운영 경험을 설명해 주세요.")),
        _replaced(0, ("f1", "10만 건을 어떻게 처리했나요?")),
        _replaced(0, ("f1", "Kafka는 어떻게 썼나요?")),
        _replaced(2, ("salary", BODIES[0])),
        _replaced(2, ("salary", "가" * 301)),
        _replaced(2, ("salary", "조건부합격 의견을 어떻게 보시나요?")),
        _replaced(2, ("salary", "입사 의향이 있으신가요?")),
    ],
)
def test_ungrounded_or_repeated_questions_are_rejected(drafts):
    with pytest.raises(ValueError):
        assemble_questions(BASES, drafts)


def test_passing_a_certificate_is_not_a_screening_result():
    drafts = _replaced(0, ("f1", "정보처리기사 합격 이후 맡은 일을 설명해 주세요."))
    assert len(assemble_questions(BASES, drafts)) == 3


@pytest.mark.parametrize(
    "verified, kind, phrase",
    [(True, "fact", "(resume.pdf 2쪽)"), (False, "unverified", "원문 근거를 찾지 못")],
)
def test_question_basis_states_whether_the_fact_was_verified(
    monkeypatch, verified, kind, phrase
):
    monkeypatch.setattr(drafting, "is_source_verified", lambda fact: verified)
    state = {
        "resume_facts": {
            "facts": [
                {
                    "fact_id": "f1",
                    "statement": "좌석 예약 API를 구현했다",
                    "source": {"document": "resume.pdf", "page": 2},
                }
            ],
            "salary_check": {"status": "부합"},
        },
        "tech_review": {"opinions": []},
        "hr_review": {"opinions": []},
    }
    base = drafting.question_bases(state)[0]
    assert base["kind"] == kind and phrase in base["lead"]


# ---------- 감사 기록 ----------
@pytest.mark.parametrize(
    "generates_text, reply, questions_by",
    [(False, None, "rules"), (True, "good", "ai"), (True, "JSON 아님", "rules")],
)
def test_card_records_who_wrote_the_questions(generates_text, reply, questions_by):
    reply = _good_questions() if reply == "good" else reply
    card = _screen(_writing_runner(PICK, reply, []), 1, generates_text=generates_text)
    assert card["audit"]["questions_by"] == questions_by
    assert card["audit"]["prompt_versions"]["tech_opinion"] == 1
    # 작성 프롬프트는 호출한 경우에만 기록
    assert ("interview_questions" in card["audit"]["prompt_versions"]) == generates_text
    assert card["audit"]["mode"] == "demo"
    assert "trace_id" not in card["audit"]


@pytest.mark.parametrize("asynchronous", [False, True])
def test_card_keeps_the_trace_id_of_the_screening(asynchronous):
    card = _screen(demo_runner, 1, tracer=MemoryTracer(), asynchronous=asynchronous)
    assert card["audit"]["trace_id"] == "mem-1"
    assert "resumed" not in card["audit"]
    notion = build_notion_payload(card, "tid")["children"][-1]["text"]
    assert "시연용 대역" in notion and "tech_opinion v1" in notion


def test_briefing_page_shows_the_audit_record():
    client = TestClient(web.build_web_app())
    client.post("/login", data={"api_key": "demo-key"})
    page = client.get("/ops").text
    thread_id = page.split("/ops/view/", 1)[1].split('"', 1)[0]
    detail = client.get(f"/ops/view/{thread_id}").text
    assert "감사 기록" in detail and thread_id in detail
    assert "질문 작성: 코드 규칙" in detail and "tech_opinion v1" in detail


def test_audit_lists_only_prompts_that_were_called():
    demo = _screen(demo_runner, 1)["audit"]["prompt_versions"]
    assert set(demo) == {"tech_opinion", "hr_opinion", "peer_debate"}
    runner = _writing_runner(PICK, _good_questions(), [])
    written = _screen(runner, 1, generates_text=True)["audit"]["prompt_versions"]
    assert set(written) == set(demo) | {"reconcile", "interview_questions"}


@pytest.mark.parametrize("asynchronous", [False, True])
def test_resumed_screening_is_marked(monkeypatch, asynchronous):
    original = domain_review.supervisor_decide

    def broken(state):
        raise RuntimeError("synthetic")

    store, thread_id = MemoryRunStore(), str(uuid.uuid4())
    saver = InMemorySaver()
    monkeypatch.setattr(domain_review, "supervisor_decide", broken)
    run = dict(store=store, thread_id=thread_id, asynchronous=asynchronous, saver=saver)
    with pytest.raises(RuntimeError):
        _screen(demo_runner, 1, **run)
    monkeypatch.setattr(domain_review, "supervisor_decide", original)

    card = _screen(demo_runner, 1, **run)

    assert card["audit"]["resumed"] is True
    notion = build_notion_payload(card, thread_id)["children"][-1]["text"]
    assert "중단 후 재개" in notion


def test_cli_setting_is_recorded_and_shown_as_real_ai(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
    monkeypatch.setenv("GEMINI_API_KEY", "k-synthetic")
    _fake_which(monkeypatch, lambda name: f"/bin/{name}")
    evaluator = web.create_evaluator()._replace(runner=demo_runner)
    monkeypatch.setattr(web, "create_evaluator", lambda: evaluator)
    client = TestClient(web.build_web_app(seed_demo=False))
    headers = {"X-API-Key": "demo-key"}
    thread_id = str(uuid.uuid4())
    body = {
        "thread_id": thread_id,
        "application_file": "candidate_backend.json",
        "resume_file": "resume_backend.pdf",
    }

    response = client.post("/v1/candidate/screen", json=body, headers=headers)

    assert response.status_code == 200, response.text
    client.post("/login", data={"api_key": "demo-key"})
    detail = client.get(f"/ops/view/{thread_id}").text
    assert "평가 방식: 실제 AI" in detail and "평가 의견은 시연용 대역" not in detail


def test_cards_without_audit_still_publish_and_render():
    card = _screen(demo_runner, 1)
    del card["audit"]
    assert "평가 방식" not in str(build_notion_payload(card, "tid"))
    store = MemoryRunStore()
    thread_id = str(uuid.uuid4())
    store.claim(thread_id, "o", "hash")
    store.save(thread_id, "completed", "compose_card", dossier=card)
    page = TestClient(
        create_app(
            graph_factory=lambda candidate: None,
            store=store,
            document_source=None,
            api_keys={"o": "demo-key"},
        )
    )
    page.post("/login", data={"api_key": "demo-key"})
    detail = page.get(f"/ops/view/{thread_id}").text
    assert "감사 정보가 기록되지 않았습니다" in detail


@pytest.mark.parametrize(
    "module, node",
    [(domain_review, "supervisor_decide"), (domain_card, "compose_card")],
)
def test_resumed_audit_keeps_prompts_used_before_the_stop(monkeypatch, module, node):
    original = getattr(module, node)

    def broken(state):
        raise RuntimeError("synthetic")

    run = dict(
        generates_text=True,
        saver=InMemorySaver(),
        store=MemoryRunStore(),
        thread_id=str(uuid.uuid4()),
    )
    runner = _writing_runner(PICK, _good_questions(), [])
    monkeypatch.setattr(module, node, broken)
    with pytest.raises(RuntimeError):
        _screen(runner, 1, **run)
    monkeypatch.setattr(module, node, original)

    audit = _screen(runner, 1, **run)["audit"]

    assert audit["resumed"] is True
    assert {"reconcile", "interview_questions"} <= set(audit["prompt_versions"])
