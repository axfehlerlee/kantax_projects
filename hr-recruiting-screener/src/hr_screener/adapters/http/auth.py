import hmac
from typing import NamedTuple
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

API_KEYS_ENV = "HR_SCREENER_API_KEYS"
INTERVIEWER_KEYS_ENV = "HR_SCREENER_INTERVIEWER_KEYS"
COOKIE_NAME = "hr_screener_key"


def parse_api_keys(raw: str | None) -> dict[str, str]:
    keys = {}
    for item in (raw or "").split(","):
        name, separator, key = item.strip().partition(":")
        if separator and name and key:
            keys[name] = key
    return keys


class Principal(NamedTuple):
    owner: str
    role: str


# 키 기반 인증 경계: 같은 소유 그룹 안의 HR·면접관 주체 구분
class ApiKeyAuth:
    def __init__(self, hr_keys: dict[str, str], interviewer_keys: dict[str, str]):
        self._credentials = [
            (key, Principal(owner, role))
            for role, keys in (("hr", hr_keys), ("interviewer", interviewer_keys))
            for owner, key in keys.items()
        ]
        secrets = [key for key, _ in self._credentials]
        if len(secrets) != len(set(secrets)) or not all(secrets):
            raise ValueError("API 키는 비어 있지 않은 고유한 값이어야 함")

    def identify(self, request: Request) -> Principal:
        supplied = (
            request.headers.get("x-api-key") or request.cookies.get(COOKIE_NAME) or ""
        )
        return self.authenticate(supplied)

    def authenticate(self, supplied: str) -> Principal:
        for key, principal in self._credentials:
            if hmac.compare_digest(supplied.encode(), key.encode()):
                return principal
        raise HTTPException(status_code=401, detail="인증 필요")

    def owner(self, request: Request) -> str:
        return self.identify(request).owner

    def hr(self, request: Request) -> str:
        principal = self.identify(request)
        if principal.role != "hr":
            raise HTTPException(status_code=403, detail="HR 권한 필요")
        return principal.owner


# 브라우저 폼 출처 검증: 교차 사이트·같은 사이트의 다른 출처 제출 차단
def require_same_origin(request: Request) -> None:
    site = request.headers.get("sec-fetch-site")
    if site is not None and site not in ("same-origin", "none"):
        raise HTTPException(status_code=403, detail="같은 출처에서만 제출할 수 있음")
    source = request.headers.get("origin") or request.headers.get("referer")
    if source is None:
        return

    def origin(url: str):
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("유효하지 않은 출처")
        return (
            parsed.scheme,
            parsed.hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
        )

    try:
        matches = origin(source) == origin(str(request.base_url))
    except ValueError:
        matches = False
    if not matches:
        raise HTTPException(status_code=403, detail="같은 출처에서만 제출할 수 있음")
