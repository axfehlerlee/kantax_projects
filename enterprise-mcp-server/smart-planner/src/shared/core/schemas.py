from datetime import datetime, timezone
from typing import Any, Generic, Self, TypeVar

from pydantic import BaseModel, Field


T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    """API 성공·실패 공통 응답."""

    success: bool
    code: str | None = None
    message: str | None = None
    errors: Any = None
    data: T | None = None
    responded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @classmethod
    def ok(
        cls,
        data: T | None = None,
        message: str = "요청이 성공적으로 처리되었습니다.",
        code: str = "OK",
    ) -> Self:
        return cls(success=True, code=code, message=message, data=data)

    @classmethod
    def fail(cls, message: str, code: str = "BAD_REQUEST", errors: Any = None) -> Self:
        return cls(success=False, code=code, message=message, errors=errors)
