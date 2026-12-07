from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from shared.core.config import settings


def get_llm() -> BaseChatModel:
    """설정값을 사용하는 채팅 모델 팩토리."""
    options = {}
    if settings.LLM_PROVIDER == "openai" and settings.API_KEY:
        options["api_key"] = settings.API_KEY
    if settings.LLM_PROVIDER == "openai" and settings.REASONING_EFFORT:
        options["reasoning_effort"] = settings.REASONING_EFFORT
    return init_chat_model(
        model=settings.LLM_MODEL,
        model_provider=settings.LLM_PROVIDER,
        **options,
    )
