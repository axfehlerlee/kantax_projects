# 공통 5 | 업무 오류의 메시지·HTTP 상태·에러 코드를 담는 예외를 정의합니다.
from typing import Generic, TypeVar
from fastapi import status


# 오류 발생 → 예외 발생 → 예외 처리기 → 표준 실패 응답


T = TypeVar("T")


# 업무 예외의 공통 메시지·상태 코드·오류 상세를 보관합니다.
class SharedException(Exception, Generic[T]):
    """모든 애플리케이션 예외의 공통 부모 클래스"""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "BAD_REQUEST",
        errors: T | None = None,
    ):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.errors: T | None = errors
        super().__init__(message)


# 잘못된 업무 요청을 HTTP 400 예외로 표현합니다.
class BadRequestException(SharedException[T]):
    def __init__(
        self, message: str, error_code: str = "BAD_REQUEST", errors: T | None = None
    ):
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=error_code,
            errors=errors,
        )


# 찾을 수 없는 리소스를 HTTP 404 예외로 표현합니다.
class NotFoundException(SharedException[None]):
    def __init__(
        self, message: str = "리소스를 찾을 수 없습니다.", error_code: str = "NOT_FOUND"
    ):
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=error_code,
            errors=None,
        )
