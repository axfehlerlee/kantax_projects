import logging
import os
import time

import httpx

from hr_screener.domain.errors import AgentCallError

API_KEY_ENV = "GEMINI_API_KEY"
MODEL_ENV = "GEMINI_MODEL"
DEFAULT_MODEL = "gemini-flash-latest"
API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
# 잠시 뒤 다시 하면 성공할 수 있는 상태 코드 (한도 초과·서버 오류)
RETRY_STATUS = {429, 500, 502, 503, 504}
RETRY_DELAY_SECONDS = 5.0
logger = logging.getLogger(__name__)


# 요청 전송: 일시 오류는 한 번만 다시 시도 (시간 초과는 대기가 두 배가 되므로 제외)
def _post(url: str, key: str, prompt: str, timeout: float) -> httpx.Response:
    for attempt in (1, 2):
        try:
            response = httpx.post(
                url,
                headers={"x-goog-api-key": key},
                json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]},
                timeout=timeout,
            )
        except httpx.TimeoutException as exc:
            raise AgentCallError("timeout", "gemini") from exc
        except httpx.HTTPError as exc:
            if attempt == 2:
                raise AgentCallError("connection", "gemini") from exc
            logger.warning("gemini 연결 실패, 다시 시도")
        else:
            if response.status_code == 200:
                return response
            logger.warning("gemini 상태 코드 %s", response.status_code)
            if attempt == 2 or response.status_code not in RETRY_STATUS:
                raise AgentCallError(
                    "http_error", f"gemini 상태 코드 {response.status_code}"
                )
        time.sleep(RETRY_DELAY_SECONDS)
    raise AgentCallError("http_error", "gemini")


# Gemini API 호출: 도구 선언 없이 텍스트만 주고받아 파일·명령에 접근할 수 없음
# 키는 URL이 아닌 헤더로 보내고, 오류에는 상태 코드만 남김
def run_gemini(prompt: str, timeout: float) -> str:
    key = (os.environ.get(API_KEY_ENV) or "").strip()
    if not key:
        raise AgentCallError("not_configured", API_KEY_ENV)
    model = (os.environ.get(MODEL_ENV) or "").strip() or DEFAULT_MODEL
    response = _post(f"{API_ROOT}/{model}:generateContent", key, prompt, timeout)
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise AgentCallError("empty_response", "gemini") from exc
