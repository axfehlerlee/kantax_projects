from langfuse import Langfuse
from langfuse.langchain import CallbackHandler

from shared.core.config import settings


class ObservabilityManager:
    """LangGraph 실행에 전달할 Langfuse 콜백 팩토리."""

    @staticmethod
    def get_langfuse_handler() -> CallbackHandler:
        public_key = settings.LANGFUSE_PUBLIC_KEY
        if not public_key or not settings.LANGFUSE_SECRET_KEY:
            return CallbackHandler()

        Langfuse(
            public_key=public_key,
            secret_key=settings.LANGFUSE_SECRET_KEY,
            base_url=settings.LANGFUSE_BASE_URL,
        )
        return CallbackHandler(public_key=public_key)
