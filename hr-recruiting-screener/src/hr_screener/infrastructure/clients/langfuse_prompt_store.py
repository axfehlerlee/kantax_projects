from typing import Any

from hr_screener.application.ports import PromptTemplate


# Langfuse 프롬프트 저장소: Langfuse SDK 클라이언트를 감싸는 얇은 어댑터
class LangfusePromptStore:
    def __init__(self, client: Any, cache_ttl_seconds: int | None = None) -> None:
        self.client = client
        self.cache_ttl_seconds = cache_ttl_seconds

    def get(
        self, name: str, label: str = "production", version: int | None = None
    ) -> PromptTemplate:
        kwargs: dict[str, Any] = (
            {"version": version} if version is not None else {"label": label}
        )
        if self.cache_ttl_seconds is not None:
            kwargs["cache_ttl_seconds"] = self.cache_ttl_seconds
        return self.client.get_prompt(name, **kwargs)

    def upsert(
        self,
        name: str,
        template: str,
        labels: tuple[str, ...] = ("production",),
    ) -> PromptTemplate:
        return self.client.create_prompt(
            name=name, type="text", prompt=template, labels=list(labels)
        )
