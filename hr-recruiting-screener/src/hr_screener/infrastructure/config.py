import json
import os
from pathlib import Path
from typing import Any

DATABASE_URL_ENV = "HR_SCREENER_DATABASE_URL"
LANGFUSE_PUBLIC_KEY_ENV = "LANGFUSE_PUBLIC_KEY"
LANGFUSE_SECRET_KEY_ENV = "LANGFUSE_SECRET_KEY"
LANGFUSE_BASE_URL_ENV = "LANGFUSE_BASE_URL"
LANGFUSE_HOST_ENV = "LANGFUSE_HOST"


# DB 접속 주소 조회: 환경 변수에서만 읽고 코드·저장소에는 두지 않음 (없으면 None)
def get_database_url() -> str | None:
    return os.environ.get(DATABASE_URL_ENV) or None


# 테스트 전용 DB 접속 주소 조회
def get_test_database_url() -> str | None:
    return os.environ.get("HR_SCREENER_TEST_DATABASE_URL") or None


# 처우 MCP 서버 주소 조회
def get_salary_mcp_url() -> str | None:
    return os.environ.get("HR_SCREENER_SALARY_MCP_URL") or None


# Langfuse 실행 모드 조회: 명시적 on·off 설정만 허용
def get_langfuse_enabled() -> bool:
    value = (os.environ.get("HR_SCREENER_LANGFUSE") or "off").strip().lower()
    if value not in ("on", "off"):
        raise ValueError("HR_SCREENER_LANGFUSE는 on 또는 off만 허용")
    return value == "on"


# .env 파일 로드: 이미 설정된 환경 변수는 유지하고 비어 있는 키만 채움
def load_dotenv_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


# Langfuse 접속 설정 조회: base_url(또는 구형 host)과 API 키 확인
def get_langfuse_settings() -> dict[str, str]:
    base_url = (
        os.environ.get(LANGFUSE_BASE_URL_ENV) or os.environ.get(LANGFUSE_HOST_ENV) or ""
    ).strip()
    public_key = (os.environ.get(LANGFUSE_PUBLIC_KEY_ENV) or "").strip()
    secret_key = (os.environ.get(LANGFUSE_SECRET_KEY_ENV) or "").strip()
    missing = [
        name
        for name, val in (
            (LANGFUSE_PUBLIC_KEY_ENV, public_key),
            (LANGFUSE_SECRET_KEY_ENV, secret_key),
            (f"{LANGFUSE_BASE_URL_ENV} (또는 {LANGFUSE_HOST_ENV})", base_url),
        )
        if not val
    ]
    if missing:
        raise RuntimeError(f"Langfuse 환경 변수 누락: {', '.join(missing)}")
    return {
        "public_key": public_key,
        "secret_key": secret_key,
        "base_url": base_url,
    }


# JSON 파일 로더: 설정·fixture 데이터 읽기
def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)
