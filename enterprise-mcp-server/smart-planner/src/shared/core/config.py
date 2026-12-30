import os
from pathlib import Path

from dotenv import load_dotenv


# 프로젝트 .env 로딩 및 기존 환경변수 우선 적용
load_dotenv(Path(__file__).resolve().parents[3] / ".env", override=False)


class Settings:
    """공통 환경 설정."""

    # 모델 연결 설정
    API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "openai")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-6-luna")
    REASONING_EFFORT: str = os.getenv(
        "REASONING_EFFORT",
        "low" if LLM_PROVIDER == "openai" and LLM_MODEL == "gpt-6-luna" else "",
    )
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

    # PostgreSQL 및 원격 MCP 연결 설정
    DATABASE_URL: str = os.getenv("DATABASE_URL", "postgresql://localhost:5432/planner_db")
    REMOTE_MCP_SSE_URL: str = os.getenv("REMOTE_MCP_SSE_URL", "http://127.0.0.1:8001/sse")

    # 직접 승인 및 외부 접근 보호 (로컬 실습 기본값)
    PLANNER_ADMIN_TOKEN: str = os.getenv("PLANNER_ADMIN_TOKEN", "")
    SLACK_SIGNING_SECRET: str = os.getenv("SLACK_SIGNING_SECRET", "")
    SLACK_APPROVER_IDS: str = os.getenv("SLACK_APPROVER_IDS", "")

    # 관측 및 로깅 설정
    LANGFUSE_PUBLIC_KEY: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    LANGFUSE_SECRET_KEY: str = os.getenv("LANGFUSE_SECRET_KEY", "")
    LANGFUSE_BASE_URL: str = os.getenv(
        "LANGFUSE_BASE_URL", os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")
    )
    LOGGING_MODE: str = os.getenv("LOGGING_MODE", "info")
    LOGGER_NAME: str = os.getenv("LOGGER_NAME", "planner-api")


settings = Settings()
