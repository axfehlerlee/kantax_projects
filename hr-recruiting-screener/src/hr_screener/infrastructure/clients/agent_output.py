import json
import math
from typing import Any

from hr_screener.application.ports import AgentResult
from hr_screener.domain.errors import AgentCallError


# 토큰 수 선별: 불리언·음수·실수 등 잘못된 보고 값 제외
def token_counts(data: Any, fields: dict[str, str]) -> dict[str, int]:
    if not isinstance(data, dict):
        return {}
    return {
        target: data[source]
        for source, target in fields.items()
        if type(data.get(source)) is int and data[source] >= 0
    }


# 포함 수치 정규화: 입력·출력 전체에 포함된 세부 토큰의 중복 집계 방지
def exclusive_counts(counts: dict[str, int]) -> dict[str, int] | None:
    for name, details in (
        ("input", ("input_cached_tokens", "input_cache_creation_tokens")),
        ("output", ("output_reasoning_tokens",)),
    ):
        if name in counts:
            subtotal = sum(counts.get(key, 0) for key in details)
            if subtotal > counts[name]:
                return None
            counts[name] -= subtotal
    return counts or None


# 실제 모델 식별자 선별: 미보고 값은 추정 없이 미상 유지
def model_name(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def parse_cli_output(participant: str, output: str) -> AgentResult:
    try:
        if participant == "claude_code":
            data = json.loads(output)
            models = data.get("modelUsage") or {}
            model = next(iter(models)) if len(models) == 1 else None
            usage = token_counts(
                data.get("usage"),
                {
                    "input_tokens": "input",
                    "output_tokens": "output",
                    "cache_read_input_tokens": "input_cached_tokens",
                    "cache_creation_input_tokens": "input_cache_creation_tokens",
                },
            )
            cost = data.get("total_cost_usd")
            valid_cost = (
                type(cost) in (int, float) and math.isfinite(cost) and cost >= 0
            )
            result = AgentResult(
                "" if data.get("is_error") else data["result"],
                model_name(model),
                usage or None,
                {"total": float(cost)} if valid_cost else None,
                "provider_error" if data.get("is_error") else None,
            )
        else:
            text, model, counts = "", None, {}
            completed = False
            error = None
            for line in output.splitlines():
                event = json.loads(line)
                kind = event.get("type")
                if kind in ("turn.failed", "error"):
                    error = "provider_error"
                model = model_name(event.get("model")) or model
                item = event.get("item") or {}
                if kind == "item.completed" and item.get("type") == "agent_message":
                    text = item["text"]
                if kind in ("turn.completed", "turn.failed"):
                    completed = kind == "turn.completed"
                    usage = token_counts(
                        event.get("usage"),
                        {
                            "input_tokens": "input",
                            "output_tokens": "output",
                            "cached_input_tokens": "input_cached_tokens",
                            "cache_write_input_tokens": "input_cache_creation_tokens",
                            "reasoning_output_tokens": "output_reasoning_tokens",
                        },
                    )
                    for key, value in usage.items():
                        counts[key] = counts.get(key, 0) + value
            if not completed and error is None:
                raise AgentCallError("incomplete_response", participant)
            result = AgentResult(text, model, exclusive_counts(counts), error=error)
        if not isinstance(result.text, str) or not result.text.strip():
            return AgentResult(
                "",
                result.model,
                result.usage_details,
                result.cost_details,
                result.error or "empty_response",
            )
        return result
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise AgentCallError("invalid_response", participant) from exc


def parse_gemini_output(body: bytes) -> AgentResult:
    try:
        data = json.loads(body)
        candidates = data.get("candidates") or []
        parts = (
            (candidates[0].get("content") or {}).get("parts", []) if candidates else []
        )
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        counts = token_counts(
            data.get("usageMetadata"),
            {
                "promptTokenCount": "input",
                "candidatesTokenCount": "output",
                "cachedContentTokenCount": "input_cached_tokens",
                "thoughtsTokenCount": "output_reasoning_tokens",
            },
        )
        # Gemini 생성 토큰과 사고 토큰의 별도 보고: 입력 캐시만 전체에서 차감
        reasoning = counts.pop("output_reasoning_tokens", None)
        usage = exclusive_counts(counts)
        if reasoning is not None:
            usage = {**(usage or {}), "output_reasoning_tokens": reasoning}
        return AgentResult(
            text,
            model_name(data.get("modelVersion")),
            usage,
            error=None if text.strip() else "empty_response",
        )
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise AgentCallError("empty_response", "gemini") from exc
