from contextlib import contextmanager
from pathlib import Path
from typing import Any

from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler
from langfuse.model import TextPromptClient

from hr_screener.application.ports import PromptTemplate
from hr_screener.application.prompts import mask_data
from hr_screener.infrastructure.config import get_langfuse_settings, load_dotenv_file

PROJECT_ROOT = Path(__file__).resolve().parents[4]


# Langfuse MaskFunction 규약 어댑터: 키워드 인자(data=...)로 전달되는 payload를 재귀 마스킹
def langfuse_mask(*, data: Any, **kwargs: Any) -> Any:
    return mask_data(data)


# Langfuse 클라이언트 생성: .env 로드 후 민감정보 재귀 마스킹(mask=langfuse_mask)을 적용해 초기화
def create_langfuse_client(env_path: Path | None = None) -> tuple[Langfuse, str]:
    load_dotenv_file(env_path or (PROJECT_ROOT / ".env"))
    settings = get_langfuse_settings()
    client = Langfuse(
        public_key=settings["public_key"],
        secret_key=settings["secret_key"],
        base_url=settings["base_url"],
        mask=langfuse_mask,
    )
    return client, settings["public_key"]


class _LangfuseObsHandle:
    def __init__(self, obs: Any) -> None:
        self._obs = obs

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
        kwargs: dict[str, Any] = {}
        if output is not None:
            kwargs["output"] = output
        if metadata is not None:
            kwargs["metadata"] = metadata
        if level is not None:
            kwargs["level"] = level
        if status_message is not None:
            kwargs["status_message"] = status_message
        for name, value in (
            ("model", model),
            ("usage_details", usage_details),
            ("cost_details", cost_details),
        ):
            if value is not None:
                kwargs[name] = value
        if kwargs:
            self._obs.update(**kwargs)


class _LangfuseTraceHandle:
    def __init__(
        self, client: Langfuse, public_key: str, root_obs: Any, trace_id: str | None
    ) -> None:
        self._client = client
        self._public_key = public_key
        self._root_obs = root_obs
        self.trace_id = trace_id

    def callbacks(self) -> list[Any]:
        return [CallbackHandler(public_key=self._public_key)]

    def set_output(self, output: Any) -> None:
        self._root_obs.update(output=output)

    def score(
        self,
        name: str,
        value: float | str,
        *,
        data_type: str | None = None,
        comment: str | None = None,
    ) -> None:
        kwargs: dict[str, Any] = {"name": name, "value": value}
        if data_type is not None:
            kwargs["data_type"] = data_type
        if comment is not None:
            kwargs["comment"] = comment
        self._client.score_current_trace(**kwargs)


# Langfuse 트레이서: 모범 사례(관측 타입·저카디널리티 이름·속성 전파·프롬프트 링크·PII 마스킹) 적용
class LangfuseTracer:
    def __init__(self, client: Langfuse, public_key: str) -> None:
        self.client = client
        self.public_key = public_key

    @contextmanager
    def trace_screening(
        self,
        thread_id: str,
        candidate: dict[str, Any],
        owner: str | None = None,
    ):
        target_role = str(candidate.get("target_role") or "unknown")
        clean_input = {
            "applicant_name": candidate.get("applicant_name"),
            "target_role": target_role,
            "years_of_exp": candidate.get("years_of_exp"),
            "expected_salary": candidate.get("expected_salary"),
            "fact_count": len(candidate.get("resume_facts") or []),
            "document_status": (candidate.get("document") or {}).get("status"),
        }
        with propagate_attributes(
            session_id=thread_id,
            user_id=owner,
            trace_name="screen-candidate",
            tags=[
                "feature:recruiting-screener",
                f"role:{target_role}",
            ],
            metadata={
                "thread_id": thread_id,
                "target_role": target_role,
            },
        ):
            with self.client.start_as_current_observation(
                as_type="agent",
                name="screen-candidate",
                input=clean_input,
            ) as root_obs:
                trace_id = self.client.get_current_trace_id()
                yield _LangfuseTraceHandle(
                    self.client, self.public_key, root_obs, trace_id
                )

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
        lf_prompt = prompt if isinstance(prompt, TextPromptClient) else None
        with self.client.start_as_current_observation(
            as_type="generation",
            name=name,
            model=model,
            prompt=lf_prompt,
            input=input_data,
            metadata=metadata,
        ) as obs:
            yield _LangfuseObsHandle(obs)

    @contextmanager
    def observe_tool(
        self,
        *,
        name: str,
        input_data: Any,
        metadata: dict[str, Any] | None = None,
    ):
        with self.client.start_as_current_observation(
            as_type="tool",
            name=name,
            input=input_data,
            metadata=metadata,
        ) as obs:
            yield _LangfuseObsHandle(obs)

    def flush(self) -> None:
        self.client.flush()

    def get_trace_url(self, trace_id: str | None = None) -> str | None:
        return self.client.get_trace_url(trace_id=trace_id)
