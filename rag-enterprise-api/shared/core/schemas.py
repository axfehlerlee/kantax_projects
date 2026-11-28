# 공통 4 | 성공·실패 API 응답의 공통 형식과 생성 메서드를 정의합니다.
from datetime import datetime, timezone
from typing import Any, Generic, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")


# data 타입을 지정할 수 있는 공통 성공·실패 응답 모델입니다.
class APIResponse(BaseModel, Generic[T]):
    success: bool = Field(description="처리 성공/실패 여부")
    code: str | None = Field(
        None, description="비즈니스 식별 코드 (성공 시 OK, 실패 시 에러 코드)"
    )
    message: str | None = Field(None, description="성공 또는 실패 시 설명")
    errors: dict[str, list[str]] | list[str] | Any | None = Field(
        None, description="실패 시 세부 오류 내용"
    )
    data: T | None = Field(None, description="성공 시 응답 데이터")
    responded_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="응답 날짜시간(UTC)",
    )

    # 전달받은 데이터를 담아 성공 응답 객체를 생성합니다.
    @classmethod
    def ok(
        cls,
        data: T | None = None,
        message: str = "요청이 성공적으로 처리되었습니다.",
        code: str = "OK",
    ) -> "APIResponse[T]":
        return cls(success=True, code=code, message=message, errors=None, data=data)

    # 메시지와 오류 상세를 담아 실패 응답 객체를 생성합니다.
    @classmethod
    def fail(
        cls,
        message: str,
        code: str = "BAD_REQUEST",
        errors: dict[str, list[str]] | list[str] | Any | None = None,
    ) -> "APIResponse[None]":
        return cls(success=False, code=code, message=message, errors=errors, data=None)
