from contextlib import contextmanager
from typing import Any

from hr_screener.application.ports import PromptTemplate
from hr_screener.application.prompts import mask_data


class _MemoryObs:
    def __init__(self, record: dict[str, Any]) -> None:
        self._record = record

    def update(
        self,
        *,
        output: Any = None,
        metadata: dict[str, Any] | None = None,
        level: str | None = None,
        status_message: str | None = None,
        model: str | None = None,
        usage_details: dict[str, int] | None = None,
        cost_details: dict[str, float] | None = None,
    ) -> None:
        if output is not None:
            self._record["output"] = mask_data(output)
        if metadata is not None:
            self._record["metadata"] = {
                **(self._record.get("metadata") or {}),
                **mask_data(metadata),
            }
        if level is not None:
            self._record["level"] = level
        if status_message is not None:
            self._record["status_message"] = status_message
        for name, value in (
            ("model", model),
            ("usage_details", usage_details),
            ("cost_details", cost_details),
        ):
            if value is not None:
                self._record[name] = value


class _MemoryTrace:
    def __init__(self, record: dict[str, Any], scores: list[dict[str, Any]]) -> None:
        self._record = record
        self._scores = scores
        self.trace_id: str | None = record["trace_id"]

    def callbacks(self) -> list[Any]:
        return []

    def set_output(self, output: Any) -> None:
        self._record["output"] = mask_data(output)

    def score(
        self,
        name: str,
        value: float | str,
        *,
        data_type: str | None = None,
        comment: str | None = None,
    ) -> None:
        self._scores.append(
            {
                "trace_id": self.trace_id,
                "name": name,
                "value": value,
                "data_type": data_type,
                "comment": comment,
            }
        )


# 메모리 트레이서: 외부 네트워크 없이 관측 계층·타입·마스킹·점수를 검증하는 테스트용 어댑터
class MemoryTracer:
    def __init__(self) -> None:
        self.traces: list[dict[str, Any]] = []
        self.observations: list[dict[str, Any]] = []
        self.scores: list[dict[str, Any]] = []
        self.flushed: int = 0

    @contextmanager
    def trace_screening(
        self,
        thread_id: str,
        candidate: dict[str, Any],
        owner: str | None = None,
    ):
        record = {
            "trace_id": f"mem-{len(self.traces) + 1}",
            "name": "screen-candidate",
            "as_type": "agent",
            "session_id": thread_id,
            "user_id": owner,
            "tags": [
                "feature:recruiting-screener",
                f"role:{candidate.get('target_role', 'unknown')}",
            ],
            "input": mask_data(
                {
                    "applicant_name": candidate.get("applicant_name"),
                    "target_role": candidate.get("target_role"),
                    "years_of_exp": candidate.get("years_of_exp"),
                    "expected_salary": candidate.get("expected_salary"),
                }
            ),
            "output": None,
        }
        self.traces.append(record)
        yield _MemoryTrace(record, self.scores)

    @contextmanager
    def observe_generation(
        self,
        *,
        name: str,
        model: str | None,
        prompt: PromptTemplate | None,
        input_data: Any,
        metadata: dict[str, Any] | None = None,
    ):
        record = {
            "as_type": "generation",
            "name": name,
            "model": model,
            "prompt_name": prompt.name if prompt is not None else None,
            "prompt_version": prompt.version if prompt is not None else None,
            "input": mask_data(input_data),
            "output": None,
            "metadata": mask_data(metadata or {}),
            "level": None,
            "status_message": None,
        }
        self.observations.append(record)
        yield _MemoryObs(record)

    @contextmanager
    def observe_tool(
        self,
        *,
        name: str,
        input_data: Any,
        metadata: dict[str, Any] | None = None,
    ):
        record = {
            "as_type": "tool",
            "name": name,
            "input": mask_data(input_data),
            "output": None,
            "metadata": mask_data(metadata or {}),
            "level": None,
            "status_message": None,
        }
        self.observations.append(record)
        yield _MemoryObs(record)

    def flush(self) -> None:
        self.flushed += 1
