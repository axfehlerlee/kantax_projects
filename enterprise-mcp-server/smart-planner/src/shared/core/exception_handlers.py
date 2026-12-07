from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.utils import is_body_allowed_for_status_code
from starlette.exceptions import HTTPException

from shared.core.exceptions import SharedException
from shared.core.logger import get_logger
from shared.core.schemas import APIResponse


logger = get_logger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    """업무 오류·입력 검증 오류·시스템 오류의 공통 응답 등록."""

    @app.exception_handler(SharedException)
    async def shared_exception_handler(request: Request, exc: SharedException) -> JSONResponse:
        logger.warning("업무 오류 [%s] %s", exc.error_code, request.method)
        response = APIResponse.fail(message=exc.message, code=exc.error_code, errors=exc.errors)
        return JSONResponse(status_code=exc.status_code, content=response.model_dump(mode="json"))

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> Response:
        if not is_body_allowed_for_status_code(exc.status_code):
            return Response(status_code=exc.status_code, headers=exc.headers)

        message = exc.detail if isinstance(exc.detail, str) else "HTTP 요청 처리 실패"
        errors = None if isinstance(exc.detail, str) else exc.detail
        response = APIResponse.fail(message=message, code=f"HTTP_{exc.status_code}", errors=errors)
        return JSONResponse(
            status_code=exc.status_code,
            content=response.model_dump(mode="json"),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors: dict[str, list[str]] = {}
        for error in exc.errors():
            loc = error["loc"]
            if loc and loc[0] == "body":
                loc = loc[1:]
            field = ".".join(map(str, loc)) or "non_field_errors"
            errors.setdefault(field, []).append(error["msg"])
        response = APIResponse.fail(
            message="요청 입력값 검증 실패", code="REQUEST_VALIDATION_ERROR", errors=errors
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=response.model_dump(mode="json"),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        route_path = getattr(request.scope.get("route"), "path", "unknown")
        logger.error("시스템 오류 [%s] %s %s", type(exc).__name__, request.method, route_path)
        response = APIResponse.fail(
            message="서버 내부 오류가 발생했습니다.", code="INTERNAL_SERVER_ERROR"
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=response.model_dump(mode="json"),
        )
