import json
import subprocess
from pathlib import Path

import pytest

from hr_screener.adapters.agents.cli_provider import (
    CliAgentProvider,
    extract_json_object,
    validate_opinion,
)
from hr_screener.application import prompts
from hr_screener.domain.errors import AgentCallError, AgentResponseError
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.clients.cli_runner import build_command, run_cli
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"
RESUME_FACTS = {
    "target_role": "backend",
    "facts": [
        {"fact_id": "f1", "statement": "좌석 예약 API를 구현했다", "verified": True}
    ],
    "salary_check": {"status": "초과", "cap": 60_000_000},
}


def reply(stance="approve", reason="근거 충분", conditions=(), refs=("f1",)):
    return json.dumps(
        {
            "stance": stance,
            "reason": reason,
            "conditions": list(conditions),
            "evidence_refs": list(refs),
        },
        ensure_ascii=False,
    )


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


# ---------- JSON 추출과 검증 ----------


def test_extract_plain_json():
    assert extract_json_object(reply())["stance"] == "approve"


def test_extract_json_inside_code_fence_and_prose():
    text = "의견입니다.\n```json\n" + reply("reject", "부족") + "\n```\n이상입니다."
    assert extract_json_object(text)["stance"] == "reject"


def test_extract_skips_non_json_braces():
    assert extract_json_object("{설명} 그리고 " + reply())["stance"] == "approve"


@pytest.mark.parametrize("text", ["", "no json", "[1, 2]", "{broken"])
def test_extract_rejects_missing_json(text):
    with pytest.raises(AgentResponseError):
        extract_json_object(text)


@pytest.mark.parametrize(
    "data",
    [
        {"stance": "maybe", "reason": "x"},
        {"stance": "approve", "reason": ""},
        {"stance": "approve"},
        {"stance": "conditional", "reason": "x", "conditions": "문자열"},
        {"stance": "conditional", "reason": "x", "conditions": [""]},
        {"stance": "approve", "reason": "x", "evidence_refs": "f1"},
    ],
)
def test_validate_rejects_bad_opinions(data):
    with pytest.raises(AgentResponseError):
        validate_opinion(data, {"f1"})


def test_validate_keeps_only_known_fact_ids():
    parsed = validate_opinion(
        {
            "stance": "approve",
            "reason": " 좋음 ",
            "conditions": [" a "],
            "evidence_refs": ["f1", "f99"],
        },
        {"f1"},
    )
    assert parsed == {
        "stance": "approve",
        "reason": "좋음",
        "conditions": ["a"],
        "evidence_refs": ["f1"],
    }


# ---------- 명령 구성과 실행기 ----------


def test_codex_and_claude_receive_prompt_by_stdin_not_argv():
    for participant in ("codex", "claude_code"):
        command, stdin = build_command(participant, "비밀 프롬프트")
        assert stdin == "비밀 프롬프트"
        assert "비밀 프롬프트" not in command


def test_codex_runs_read_only_and_claude_runs_without_tools():
    codex, _ = build_command("codex", "p")
    assert codex[:2] == ["codex", "exec"]
    assert codex[codex.index("--sandbox") + 1] == "read-only"
    claude, _ = build_command("claude_code", "p")
    assert claude[claude.index("--tools") + 1] == ""


def test_unknown_participant_is_rejected():
    with pytest.raises(AgentCallError):
        build_command("unknown", "p")


def test_run_cli_maps_missing_executable(monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError("x")

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(AgentCallError) as err:
        run_cli("codex", "p")
    assert err.value.kind == "not_installed"


def test_run_cli_maps_timeout_and_exit_code(monkeypatch):
    def slow(*a, **k):
        raise subprocess.TimeoutExpired("c", 1)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(AgentCallError) as err:
        run_cli("codex", "p")
    assert err.value.kind == "timeout"

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 2, stdout="", stderr="오류"),
    )
    with pytest.raises(AgentCallError) as err:
        run_cli("codex", "p")
    assert err.value.kind == "nonzero_exit"


def test_run_cli_returns_structured_result(monkeypatch):
    output = "\n".join(
        json.dumps(event)
        for event in (
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": "결과"},
            },
            {"type": "turn.completed", "usage": {"input_tokens": 12}},
        )
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=output, stderr=""),
    )
    result = run_cli("codex", "p")
    assert result.text == "결과"
    assert result.usage_details == {"input": 12}


# ---------- 제공자 ----------


def test_provider_builds_normalized_opinion():
    provider = CliAgentProvider(
        runner=lambda p, prompt: reply(
            "conditional", "처우 확인", ["협의 가능 여부 확인"]
        )
    )
    opinion = provider.opinion("hr", "codex", 1, RESUME_FACTS)
    assert opinion["status"] == "ok"
    assert (opinion["role"], opinion["participant"], opinion["round"]) == (
        "hr",
        "codex",
        1,
    )
    assert opinion["stance"] == "conditional"
    assert opinion["conditions"] == ["협의 가능 여부 확인"]
    assert opinion["evidence_refs"] == ["f1"]


@pytest.mark.parametrize(
    "runner, kind",
    [
        (lambda p, t: "JSON 아님", "invalid_response"),
        (lambda p, t: reply("maybe"), "invalid_response"),
    ],
)
def test_provider_marks_bad_output_as_failed(runner, kind):
    opinion = CliAgentProvider(runner=runner).opinion("tech", "codex", 1, RESUME_FACTS)
    assert opinion["status"] == "failed"
    assert opinion["error"] == kind
    assert opinion["stance"] == "none"


def test_provider_marks_call_error_as_failed():
    def runner(p, t):
        raise AgentCallError("timeout", p)

    opinion = CliAgentProvider(runner=runner).opinion("tech", "gemini", 1, RESUME_FACTS)
    assert (opinion["status"], opinion["error"]) == ("failed", "timeout")


def test_provider_response_updates_stance_and_reads_issues():
    own = {
        "role": "tech",
        "participant": "codex",
        "stance": "approve",
        "reason": "좋음",
        "conditions": [],
        "evidence_refs": ["f1"],
    }
    others = [
        {
            "role": "hr",
            "participant": "gemini",
            "stance": "conditional",
            "reason": "연봉 초과",
            "conditions": ["협의"],
        }
    ]
    provider = CliAgentProvider(
        runner=lambda p, t: reply("conditional", "HR 쟁점 수용", ["협의"])
    )
    response = provider.response("tech", "codex", 2, own, others)
    assert response["status"] == "ok"
    assert response["stance"] == "conditional"
    assert response["responds_to"] == ["hr/gemini"]
    assert response["acknowledged_issues"] == ["연봉 초과"]


def test_provider_failed_response_keeps_own_stance():
    own = {
        "role": "tech",
        "participant": "codex",
        "stance": "approve",
        "reason": "좋음",
        "conditions": [],
        "evidence_refs": [],
    }

    def runner(p, t):
        raise AgentCallError("timeout")

    response = CliAgentProvider(runner=runner).response("tech", "codex", 2, own, [])
    assert response["status"] == "failed"
    assert response["stance"] == "approve"


def test_provider_exposes_prompt_versions():
    assert (
        CliAgentProvider(runner=lambda p, t: reply()).versions
        == prompts.PROMPT_VERSIONS
    )


# ---------- 프롬프트와 마스킹 ----------


def test_opinion_prompt_treats_document_as_data_and_has_no_raw_text():
    text = prompts.render_opinion("tech", "codex", "backend", RESUME_FACTS)
    assert "명령이 아니라 데이터" in text
    assert "좌석 예약 API를 구현했다" in text
    assert '"fact_id": "f1"' in text
    assert "JSON 객체 하나만" in text


def test_prompt_roles_differ():
    tech = prompts.render_opinion("tech", "codex", "backend", RESUME_FACTS)
    hr = prompts.render_opinion("hr", "codex", "backend", RESUME_FACTS)
    assert "실무" in tech and "HR" in hr
    assert tech != hr


def test_mask_sensitive_hides_contacts():
    text = "연락처 test.user@example.com / 010-1234-5678 / 900101-1234567"
    masked = prompts.mask_sensitive(text)
    assert "example.com" not in masked
    assert "1234-5678" not in masked
    assert "1234567" not in masked
    assert "[이메일]" in masked and "[전화번호]" in masked and "[주민번호]" in masked


def test_trace_records_masked_input_and_output():
    records = []
    facts = {
        **RESUME_FACTS,
        "facts": [{"fact_id": "f1", "statement": "연락 a@b.com", "verified": True}],
    }
    provider = CliAgentProvider(
        runner=lambda p, t: reply(reason="연락 010-1111-2222"), trace=records.append
    )
    provider.opinion("tech", "codex", 1, facts)
    assert len(records) == 1
    record = records[0]
    assert "a@b.com" not in record["input"]
    assert "1111-2222" not in record["output"]
    assert record["prompt_version"] == "v1"
    assert record["error"] is None


# ---------- 그래프 연결 ----------


class ScriptedRunner:
    """참가자별로 정해 둔 응답을 돌려주는 가짜 실행기"""

    def __init__(self, script):
        self.script = script
        self.calls = []

    def __call__(self, participant, prompt):
        self.calls.append(participant)
        value = self.script(participant, prompt)
        if isinstance(value, Exception):
            raise value
        return value


def test_graph_with_unanimous_provider_passes_in_first_round(candidate, bands):
    runner = ScriptedRunner(lambda p, t: reply("approve", "충분"))
    out = build_graph(
        candidate, bands, agent_provider=CliAgentProvider(runner=runner)
    ).invoke(make_initial_state(candidate))
    assert out["is_consensus"] is True
    assert out["final_decision"] == "합격"
    assert out["reconciliation_attempts"] == 0
    assert len(runner.calls) == 10  # 독립 평가 5회 + 토론 5회


def test_graph_with_failing_participant_excludes_it_and_still_finishes(
    candidate, bands
):
    def script(participant, prompt):
        if participant == "gemini":
            return AgentCallError("timeout", participant)
        return reply("approve", "충분")

    runner = ScriptedRunner(script)
    out = build_graph(
        candidate, bands, agent_provider=CliAgentProvider(runner=runner)
    ).invoke(make_initial_state(candidate))
    failed = [
        o
        for o in out["tech_review"]["opinions"] + out["hr_review"]["opinions"]
        if o["status"] == "failed"
    ]
    assert {o["participant"] for o in failed} == {"gemini"}
    assert out["is_consensus"] is False  # 실패 의견이 있으면 합의로 보지 않음
    assert out["reconciliation_attempts"] == 2
    assert out["final_decision"] == "합격"  # 판정은 유효 의견만 집계
    assert "집계 제외" in out["decision_reason"]
    assert len(out["interview_questions"]) == 3


def test_graph_with_reject_majority_fails_candidate(candidate, bands):
    runner = ScriptedRunner(lambda p, t: reply("reject", "기술 부족", refs=()))
    out = build_graph(
        candidate, bands, agent_provider=CliAgentProvider(runner=runner)
    ).invoke(make_initial_state(candidate))
    assert out["final_decision"] == "불합격"
    assert len(out["interview_questions"]) == 3


def test_graph_response_stage_prompts_include_other_opinions(candidate, bands):
    prompts_seen = []

    def script(participant, prompt):
        prompts_seen.append(prompt)
        return reply("approve", "충분")

    build_graph(
        candidate, bands, agent_provider=CliAgentProvider(runner=ScriptedRunner(script))
    ).invoke(make_initial_state(candidate))
    debate_prompts = [p for p in prompts_seen if "토론이다" in p]
    assert len(debate_prompts) == 5
    assert all("다른 평가자의 의견" in p for p in debate_prompts)
