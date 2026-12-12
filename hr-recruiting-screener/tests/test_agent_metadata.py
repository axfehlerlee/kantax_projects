import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from hr_screener.adapters.agents.cli_provider import CliAgentProvider
from hr_screener.adapters.agents.demo_runner import demo_runner
from hr_screener.adapters.memory.tracer import MemoryTracer
from hr_screener.application.ports import AgentResult
from hr_screener.domain.errors import AgentCallError
from hr_screener.infrastructure.clients.agent_output import (
    parse_cli_output,
    parse_gemini_output,
)
from hr_screener.infrastructure.clients.langfuse_tracer import _LangfuseObsHandle


def codex_output(usage=None, text="reply", model=None):
    return "\n".join(
        json.dumps(event)
        for event in (
            {"type": "thread.started", "model": model},
            {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
            {"type": "turn.completed", "usage": usage},
        )
    )


def test_codex_usage_excludes_cached_and_reasoning_subtotals():
    result = parse_cli_output(
        "codex",
        codex_output(
            {
                "input_tokens": 100,
                "cached_input_tokens": 40,
                "cache_write_input_tokens": 10,
                "output_tokens": 30,
                "reasoning_output_tokens": 20,
            }
        ),
    )
    assert result.text == "reply"
    assert result.model is None
    assert result.cost_details is None
    assert result.usage_details == {
        "input": 50,
        "input_cached_tokens": 40,
        "input_cache_creation_tokens": 10,
        "output": 10,
        "output_reasoning_tokens": 20,
    }
    assert sum(result.usage_details.values()) == 130


@pytest.mark.parametrize("bad", [-1, True, 2.5, "2", None])
def test_bad_optional_usage_does_not_break_valid_text(bad):
    result = parse_cli_output("codex", codex_output({"input_tokens": bad}))
    assert result.text == "reply"
    assert result.usage_details is None


def test_usage_zero_and_unreported_values_remain_distinct():
    assert parse_cli_output("codex", codex_output()).usage_details is None
    assert parse_cli_output(
        "codex", codex_output({"input_tokens": 0})
    ).usage_details == {"input": 0}
    assert (
        parse_cli_output(
            "codex", codex_output({"input_tokens": 2, "cached_input_tokens": 3})
        ).usage_details
        is None
    )


@pytest.mark.parametrize(
    "cost, expected",
    [
        (0, {"total": 0.0}),
        (0.25, {"total": 0.25}),
        (None, None),
        (-1, None),
        (True, None),
        (float("nan"), None),
    ],
)
def test_claude_reports_exact_model_cache_usage_and_cost(cost, expected):
    result = parse_cli_output(
        "claude_code",
        json.dumps(
            {
                "result": "reply",
                "is_error": False,
                "total_cost_usd": cost,
                "modelUsage": {"claude-exact": {}},
                "usage": {
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "cache_read_input_tokens": 20,
                    "cache_creation_input_tokens": 3,
                },
            }
        ),
    )
    assert result.model == "claude-exact"
    assert result.cost_details == expected
    assert sum(result.usage_details.values()) == 38


def test_gemini_reports_response_model_and_separate_thinking_usage():
    body = {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "hidden", "thought": True}, {"text": "reply"}]
                }
            }
        ],
        "modelVersion": "gemini-exact",
        "usageMetadata": {
            "promptTokenCount": 100,
            "cachedContentTokenCount": 40,
            "candidatesTokenCount": 10,
            "thoughtsTokenCount": 20,
        },
    }
    result = parse_gemini_output(json.dumps(body).encode())
    assert result.text == "reply" and result.model == "gemini-exact"
    assert result.usage_details == {
        "input": 60,
        "input_cached_tokens": 40,
        "output": 10,
        "output_reasoning_tokens": 20,
    }
    assert result.cost_details is None


@pytest.mark.parametrize(
    "participant, output",
    [
        ("codex", "{}"),
        ("codex", "invalid"),
        ("claude_code", "{}"),
        ("claude_code", "[]"),
    ],
)
def test_invalid_or_failed_cli_response_never_becomes_success(participant, output):
    with pytest.raises(AgentCallError) as error:
        parse_cli_output(participant, output)
    assert "secret" not in str(error.value)


def test_parallel_calls_keep_their_own_metadata_and_legacy_string_support():
    participants = ("codex", "claude_code", "gemini")
    counts = {participant: index + 1 for index, participant in enumerate(participants)}
    barrier = Barrier(3)
    tracer = MemoryTracer()

    def runner(participant, prompt):
        barrier.wait(timeout=3)
        return AgentResult(
            demo_runner(participant, prompt),
            f"exact-{participant}",
            {"input": counts[participant]},
        )

    provider = CliAgentProvider(runner, tracer=tracer)
    facts = {
        "facts": [{"fact_id": "f1", "statement": "좌석 예약 API"}],
        "target_role": "backend",
        "salary_check": {"status": "부합"},
    }
    with ThreadPoolExecutor(max_workers=3) as executor:
        opinions = list(
            executor.map(lambda p: provider.opinion("tech", p, 1, facts), participants)
        )
    assert all(opinion["status"] == "ok" for opinion in opinions)
    for record in tracer.observations:
        participant = record["metadata"]["participant"]
        assert record["model"] == f"exact-{participant}"
        assert record["usage_details"] == {"input": counts[participant]}
    legacy = CliAgentProvider(demo_runner).opinion("tech", "codex", 1, facts)
    assert legacy["status"] == "ok"


def test_invalid_answer_still_records_consumed_usage():
    tracer = MemoryTracer()
    provider = CliAgentProvider(
        lambda *args: AgentResult("bad-json", "exact", {"input": 10}), tracer=tracer
    )
    result = provider.opinion(
        "tech", "codex", 1, {"facts": [], "target_role": "backend", "salary_check": {}}
    )
    assert result["status"] != "ok"
    assert tracer.observations[0]["usage_details"] == {"input": 10}
    assert tracer.observations[0]["level"] == "ERROR"


def test_langfuse_generation_receives_model_usage_and_reported_cost():
    class Observation:
        def update(self, **kwargs):
            self.values = kwargs

    observation = Observation()
    _LangfuseObsHandle(observation).update(
        model="exact", usage_details={"input": 0}, cost_details={"total": 0.0}
    )
    assert observation.values == {
        "model": "exact",
        "usage_details": {"input": 0},
        "cost_details": {"total": 0.0},
    }


@pytest.mark.parametrize(
    "case",
    [
        "codex-empty",
        "codex-failed",
        "claude-empty",
        "claude-error",
        "gemini-empty",
        "gemini-thought-only",
    ],
)
def test_failed_generation_keeps_consumed_usage_and_cost(case):
    if case.startswith("codex"):
        raw = codex_output({"input_tokens": 10}, text="")
        if case.endswith("failed"):
            raw = raw.replace('"turn.completed"', '"turn.failed"')
        result = parse_cli_output("codex", raw)
    elif case.startswith("claude"):
        result = parse_cli_output(
            "claude_code",
            json.dumps(
                {
                    "is_error": case.endswith("error"),
                    "result": "" if case.endswith("empty") else "secret",
                    "usage": {"input_tokens": 10},
                    "total_cost_usd": 0.25,
                }
            ),
        )
    else:
        data = {"usageMetadata": {"promptTokenCount": 10}, "candidates": []}
        if case.endswith("thought-only"):
            data["candidates"] = [
                {"content": {"parts": [{"thought": True, "text": "secret"}]}}
            ]
        result = parse_gemini_output(json.dumps(data).encode())
    assert result.error is not None
    tracer = MemoryTracer()
    provider = CliAgentProvider(lambda *args: result, tracer=tracer)
    opinion = provider.opinion(
        "tech", "codex", 1, {"facts": [], "target_role": "backend", "salary_check": {}}
    )
    assert opinion["status"] != "ok"
    record = tracer.observations[0]
    assert record["usage_details"] == {"input": 10}
    assert record["level"] == "ERROR"
    if case.startswith("claude"):
        assert record["cost_details"] == {"total": 0.25}
    assert "secret" not in json.dumps(record)


def test_nonzero_cli_exit_preserves_reported_usage(monkeypatch):
    import subprocess
    from hr_screener.infrastructure.clients import cli_runner

    raw = json.dumps(
        {"is_error": True, "usage": {"input_tokens": 10}, "total_cost_usd": 0.25}
    )
    monkeypatch.setattr(
        cli_runner.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args, 1, stdout=raw, stderr="secret"
        ),
    )
    result = cli_runner.run_cli("claude_code", "p")
    assert result.error == "provider_error"
    assert result.usage_details == {"input": 10}
    assert result.cost_details == {"total": 0.25}
    assert result.text == ""
