import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from hr_screener.domain.errors import AgentCallError
from hr_screener.infrastructure.clients import cli_runner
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


def test_gemini_is_never_executed(monkeypatch):
    monkeypatch.setattr(
        cli_runner.subprocess, "run", lambda *a, **k: pytest.fail("실행되면 안 됨")
    )
    with pytest.raises(AgentCallError) as caught:
        run_cli("gemini", "p")
    assert caught.value.kind == "unsupported"


def test_child_runs_in_empty_dir_without_app_secrets(monkeypatch):
    for name in ("LANGFUSE_SECRET_KEY", "HR_SCREENER_API_KEYS", "DATABASE_URL"):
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
    assert web.create_evaluator_runner() is web.demo_runner


def test_cli_evaluator_requires_installed_tools(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
    _fake_which(monkeypatch, lambda name: None)
    with pytest.raises(ValueError, match="codex"):
        web.create_evaluator_runner()


def test_unknown_evaluator_is_rejected(monkeypatch):
    monkeypatch.setenv(web.EVALUATOR_ENV, "gpt")
    with pytest.raises(ValueError):
        web.create_evaluator_runner()


def test_new_screening_uses_cli_while_seeded_demo_does_not(monkeypatch):
    from fastapi.testclient import TestClient

    calls = []

    def fake_cli(participant, prompt):
        calls.append(participant)
        raise AgentCallError("timeout", participant)

    monkeypatch.setenv(web.EVALUATOR_ENV, "cli")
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
    assert {"codex", "claude_code"} <= set(calls)
    assert "평가 미완료" in response.text  # 모든 호출 실패는 합격으로 세지 않음
