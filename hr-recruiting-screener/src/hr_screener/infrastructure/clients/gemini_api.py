import json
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


# 요청 한 번: 응답 본문을 받는 동안에도 마감 시각을 확인해 전체 시간을 제한
def _request(url: str, key: str, prompt: str, deadline: float) -> tuple[int, bytes]:
    with httpx.stream(
        "POST",
        url,
        headers={"x-goog-api-key": key},
        json={"contents": [{"role": "user", "parts": [{"text": prompt}]}]},
        timeout=max(deadline - time.monotonic(), 0.001),
    ) as response:
        body = bytearray()
        for chunk in response.iter_bytes():
            if time.monotonic() > deadline:
                raise AgentCallError("timeout", "gemini")
            body.extend(chunk)
        return response.status_code, bytes(body)


# 요청 전송: 일시 오류는 한 번만 다시 시도, 재시도까지 합쳐 제한 시간 안에서 끝냄
def _post(url: str, key: str, prompt: str, timeout: float) -> bytes:
    deadline = time.monotonic() + timeout
    for attempt in (1, 2):
        # 남은 시간이 대기 시간보다 짧으면 다시 시도하지 않음
        last = attempt == 2 or deadline - time.monotonic() <= RETRY_DELAY_SECONDS
        try:
            status, body = _request(url, key, prompt, deadline)
        except httpx.TimeoutException as exc:
            raise AgentCallError("timeout", "gemini") from exc
        except httpx.HTTPError as exc:
            if last:
                raise AgentCallError("connection", "gemini") from exc
            logger.warning("gemini 연결 실패, 다시 시도")
        else:
            if status == 200:
                return body
            logger.warning("gemini 상태 코드 %s", status)
            if last or status not in RETRY_STATUS:
                raise AgentCallError("http_error", f"gemini 상태 코드 {status}")
        time.sleep(RETRY_DELAY_SECONDS)
    raise AgentCallError("http_error", "gemini")


# Gemini API 호출: 도구 선언 없이 텍스트만 주고받아 파일·명령에 접근할 수 없음
# 키는 URL이 아닌 헤더로 보내고, 오류에는 상태 코드만 남김
def run_gemini(prompt: str, timeout: float) -> str:
    key = (os.environ.get(API_KEY_ENV) or "").strip()
    if not key:
        raise AgentCallError("not_configured", API_KEY_ENV)
    model = (os.environ.get(MODEL_ENV) or "").strip() or DEFAULT_MODEL
    body = _post(f"{API_ROOT}/{model}:generateContent", key, prompt, timeout)
    try:
        parts = json.loads(body)["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise AgentCallError("empty_response", "gemini") from exc
    if not text.strip():
        raise AgentCallError("empty_response", "gemini")
    return text
