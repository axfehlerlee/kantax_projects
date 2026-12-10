import json
import subprocess
import threading
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from hr_screener.adapters.agents.cli_provider import validate_drafted_questions
from hr_screener.domain.errors import AgentCallError, AgentResponseError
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
    assert run_cli("gemini", "프롬프트", timeout=7) == "결과"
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
    for name in ("LANGFUSE_SECRET_KEY", "HR_SCREENER_API_KEYS", "DATABASE_URL", "GEMINI_API_KEY"):
        monkeypatch.setenv(name, "secret")
    monkeypatch.setenv("OPENAI_API_KEY", "cli-auth")
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs)
        seen["files"] = list(Path(kwargs["cwd"]).iterdir())
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr(cli_runner.subprocess, "run", fake_run)
    assert run_cli("codex", "p") == "ok"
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
    assert web.create_evaluator() == (web.demo_runner, 1, 120.0, False)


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
    from fastapi.testclient import TestClient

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


OK = httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})


@pytest.mark.parametrize(
    "first", [httpx.Response(503), httpx.ConnectError("down")], ids=["503", "network"]
)
def test_gemini_retries_transient_failure_once(monkeypatch, first):
    calls = _sequence_post(monkeypatch, first, OK)
    assert run_cli("gemini", "p") == "ok"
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
def _screen(runner, max_workers, generates_text=False):
    import uuid

    from langgraph.checkpoint.memory import InMemorySaver

    from hr_screener.adapters.memory.run_store import MemoryRunStore
    from hr_screener.application.screening import run_screening
    from hr_screener.infrastructure.config import load_json
    from hr_screener.infrastructure.graph.workflow import build_graph

    fixtures = Path(__file__).parent.parent / "fixtures"
    candidate = load_json(fixtures / "candidate_backend.json")
    provider = web.make_demo_provider(
        load_json(fixtures / "role_rubrics.json"),
        runner=runner,
        max_workers=max_workers,
        generates_text=generates_text,
    )
    graph = build_graph(
        candidate,
        load_json(fixtures / "salary_bands.json"),
        checkpointer=InMemorySaver(),
        agent_provider=provider,
    )
    tid = str(uuid.uuid4())
    return run_screening(graph, candidate, tid, MemoryRunStore(), owner="o")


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
        return web.demo_runner(participant, prompt)

    card = _screen(runner, max_workers=3)
    assert [o["participant"] for o in card["tech_review"]["opinions"]] == [
        "codex",
        "claude_code",
        "gemini",
    ]
    assert all(o["status"] == "ok" for o in card["tech_review"]["opinions"])
    assert card["decision"] == _screen(web.demo_runner, 1)["decision"]


def test_cli_settings_run_three_at_once_and_wait_longer(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
    monkeypatch.setenv("GEMINI_API_KEY", "k-synthetic")
    _fake_which(monkeypatch, lambda name: f"/bin/{name}")
    assert web.create_evaluator() == (web.run_cli, 3, 600.0, True)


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
DRAFTED = ["역할을 설명해 주세요.", "협의 범위를 말씀해 주세요.", "결과를 설명해 주세요."]


def _writing_runner(proposal_reply, question_reply, calls):
    def runner(participant, prompt):
        if RECONCILE_MARK in prompt:
            calls.append(("reconcile", participant))
            return proposal_reply
        if QUESTION_MARK in prompt:
            calls.append(("questions", participant))
            return question_reply
        return web.demo_runner(participant, prompt)

    return runner


def test_ai_writes_proposal_and_questions_without_changing_the_decision():
    calls = []
    runner = _writing_runner(
        json.dumps({"proposal": "연봉 협의 가능 여부를\n확인"}),
        json.dumps({"interview_questions": DRAFTED}),
        calls,
    )
    card = _screen(runner, 1, generates_text=True)
    assert card["interview_questions"] == DRAFTED
    assert "[조정 1회] 조정안: 연봉 협의 가능 여부를 확인" in card["reconciliation"]["reasons"]
    assert {participant for _, participant in calls} == {"claude_code"}
    assert calls[-1][0] == "questions"
    assert card["decision"]["final_decision"] == "조건부합격"


def test_unusable_ai_text_falls_back_to_rules():
    runner = _writing_runner("JSON 아님", "JSON 아님", [])
    card = _screen(runner, 1, generates_text=True)
    assert card["interview_questions"] == _screen(web.demo_runner, 1)[
        "interview_questions"
    ]


def test_demo_mode_never_asks_ai_to_write():
    calls = []
    _screen(_writing_runner("", "", calls), 1)
    assert calls == []


@pytest.mark.parametrize(
    "questions",
    [
        DRAFTED[:2],
        [*DRAFTED[:2], " "],
        [*DRAFTED[:2], "가" * 301],
        [*DRAFTED[:2], "조건부합격 의견에 대해 어떻게 생각하시나요?"],
        "질문",
    ],
)
def test_unsuitable_questions_are_rejected(questions):
    with pytest.raises(AgentResponseError):
        validate_drafted_questions({"interview_questions": questions})
