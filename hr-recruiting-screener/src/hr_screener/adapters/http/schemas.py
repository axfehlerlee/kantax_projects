from typing import Any

from pydantic import BaseModel, Field, field_validator

from hr_screener.domain.state import validate_thread_id


# 심사 요청: 화면이 만든 UUIDv4 심사 ID와 지원서·이력서 파일 식별자
class ScreenRequest(BaseModel):
    thread_id: str
    application_file: str = Field(min_length=1, max_length=200)
    resume_file: str = Field(min_length=1, max_length=200)

    @field_validator("thread_id")
    @classmethod
    def check_thread_id(cls, value: str) -> str:
        try:
            return validate_thread_id(value)
        except ValueError as exc:
            raise ValueError("심사 ID는 UUIDv4 형식이어야 함") from exc


# 심사 결과 응답: 진행 상태와 카드(dossier), 발행 상태
class DossierResponse(BaseModel):
    thread_id: str
    status: str
    current_stage: str | None = None
    last_error: str | None = None
    dossier: dict[str, Any] | None = None
    publication: dict[str, Any] | None = None


# 진행 중·오류 응답: 상태와 조회 경로 안내
class StatusResponse(BaseModel):
    detail: str
    thread_id: str | None = None
    status: str | None = None
    dossier_url: str | None = None
