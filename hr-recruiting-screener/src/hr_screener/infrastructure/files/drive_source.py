import re
import time
from typing import Any

import httpx
import jwt

from hr_screener.domain.errors import DocumentFetchError

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
PDF_MIME_TYPE = "application/pdf"
DEFAULT_MAX_BYTES = 20 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 20.0
TOKEN_LIFETIME_SECONDS = 3600
TOKEN_REFRESH_MARGIN_SECONDS = 60
# 파일 식별자 형식: Drive 파일 ID만 허용 (URL·경로·공백 문자 거부)
FILE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{10,100}$")
# 외부로 노출하는 오류 문구: Drive 응답 내용·인증 정보는 담지 않음
FETCH_FAILED_MESSAGE = "문서를 가져올 수 없음"


# Drive 문서 수집기: 서비스 계정으로 지정 폴더 바로 아래의 PDF만 읽음 (DocumentSource 구현)
class DriveDocumentSource:
    def __init__(
        self,
        folder_id: str,
        credentials: dict[str, Any],
        client: httpx.Client | None = None,
        max_bytes: int = DEFAULT_MAX_BYTES,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        clock: Any = time.time,
    ):
        if not FILE_ID_PATTERN.match(folder_id or ""):
            raise ValueError("Drive 폴더 ID 형식 오류")
        for key in ("client_email", "private_key"):
            if not credentials.get(key):
                raise ValueError(f"서비스 계정 정보에 {key} 없음")
        self.folder_id = folder_id
        self._email = credentials["client_email"]
        self._private_key = credentials["private_key"]
        self._token_uri = credentials.get("token_uri") or DEFAULT_TOKEN_URI
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._max_bytes = max_bytes
        self._clock = clock
        self._token: str | None = None
        self._token_expires_at = 0.0

    # 문서 수집: 폴더·형식·크기 검증 후 내용과 메타데이터 반환
    def fetch(self, file_ref: str) -> dict[str, Any]:
        # 형식 검증을 네트워크 호출보다 먼저 수행: URL·경로 입력은 Drive로 보내지 않음
        if not isinstance(file_ref, str) or not FILE_ID_PATTERN.match(file_ref):
            raise DocumentFetchError(FETCH_FAILED_MESSAGE)
        try:
            meta = self._get_metadata(file_ref)
            self._check_allowed(meta)
            content = self._download(file_ref)
        except (httpx.HTTPError, ValueError, KeyError, jwt.PyJWTError) as exc:
            raise DocumentFetchError(FETCH_FAILED_MESSAGE) from exc
        if len(content) > self._max_bytes:
            raise DocumentFetchError(FETCH_FAILED_MESSAGE)
        return {
            "file_id": file_ref,
            "name": meta["name"],
            "modified": meta["modifiedTime"],
            "content": content,
        }

    # 접근 토큰 조회: 서비스 계정 JWT를 교환하고 만료 직전까지 재사용
    def _access_token(self) -> str:
        now = self._clock()
        if self._token and now < self._token_expires_at - TOKEN_REFRESH_MARGIN_SECONDS:
            return self._token
        assertion = jwt.encode(
            {
                "iss": self._email,
                "scope": DRIVE_SCOPE,
                "aud": self._token_uri,
                "iat": int(now),
                "exp": int(now) + TOKEN_LIFETIME_SECONDS,
            },
            self._private_key,
            algorithm="RS256",
        )
        response = self._client.post(
            self._token_uri,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        response.raise_for_status()
        body = response.json()
        self._token = body["access_token"]
        self._token_expires_at = now + float(
            body.get("expires_in", TOKEN_LIFETIME_SECONDS)
        )
        return self._token

    # 인증 헤더 구성: 매 호출마다 유효한 토큰 사용
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token()}"}

    # 파일 메타데이터 조회: 허용 판단에 필요한 항목만 요청
    def _get_metadata(self, file_id: str) -> dict[str, Any]:
        response = self._client.get(
            f"{DRIVE_FILES_URL}/{file_id}",
            params={
                "fields": "id,name,mimeType,modifiedTime,size,parents,trashed",
                "supportsAllDrives": "true",
            },
            headers=self._headers(),
        )
        response.raise_for_status()
        return response.json()

    # 허용 조건 검사: 지정 폴더 바로 아래, 휴지통 아님, PDF, 크기 상한 이내
    def _check_allowed(self, meta: dict[str, Any]) -> None:
        if meta.get("trashed"):
            raise DocumentFetchError(FETCH_FAILED_MESSAGE)
        if self.folder_id not in (meta.get("parents") or []):
            raise DocumentFetchError(FETCH_FAILED_MESSAGE)
        if meta.get("mimeType") != PDF_MIME_TYPE:
            raise DocumentFetchError(FETCH_FAILED_MESSAGE)
        if int(meta.get("size", 0)) > self._max_bytes:
            raise DocumentFetchError(FETCH_FAILED_MESSAGE)

    # 파일 내용 내려받기: 메모리로만 읽고 디스크에는 저장하지 않음
    def _download(self, file_id: str) -> bytes:
        response = self._client.get(
            f"{DRIVE_FILES_URL}/{file_id}",
            params={"alt": "media", "supportsAllDrives": "true"},
            headers=self._headers(),
        )
        response.raise_for_status()
        return response.content
