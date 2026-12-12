from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from hr_screener.domain.state import validate_thread_id


# 직접 입력 지원서: 이름·직무·연차·처우의 경계 값 검증
class ApplicantInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    applicant_name: str = Field(min_length=1, max_length=100)
    target_role: str = Field(min_length=1, max_length=50, pattern=r"^[a-z][a-z0-9_-]*$")
    years_of_exp: float | None = Field(default=None, ge=0, le=80, allow_inf_nan=False)
    expected_salary: int | None = Field(default=None, ge=0, le=10_000_000_000)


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
