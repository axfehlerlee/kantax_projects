import os

import httpx

from hr_screener.domain.errors import AgentCallError

API_KEY_ENV = "GEMINI_API_KEY"
MODEL_ENV = "GEMINI_MODEL"
DEFAULT_MODEL = "gemini-flash-latest"
API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"


# Gemini API 호출: 도구 선언 없이 텍스트만 주고받아 파일·명령에 접근할 수 없음
# 키는 URL이 아닌 헤더로 보내고, 오류에는 상태 코드만 남김
def run_gemini(prompt: str, timeout: float) -> str:
    key = (os.environ.get(API_KEY_ENV) or "").strip()
    if not key:
        raise AgentCallError("not_configured", API_KEY_ENV)
    model = (os.environ.get(MODEL_ENV) or "").strip() or DEFAULT_MODEL
    try:
        response = httpx.post(
            f"{API_ROOT}/{model}:generateContent",
            headers={"x-goog-api-key": key},
            json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]},
            timeout=timeout,
        )
    except httpx.TimeoutException as exc:
        raise AgentCallError("timeout", "gemini") from exc
    except httpx.HTTPError as exc:
        raise AgentCallError("connection", "gemini") from exc
    if response.status_code != 200:
        raise AgentCallError("http_error", f"gemini 상태 코드 {response.status_code}")
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise AgentCallError("empty_response", "gemini") from exc
