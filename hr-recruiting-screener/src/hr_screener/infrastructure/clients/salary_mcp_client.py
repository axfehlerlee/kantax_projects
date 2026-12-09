import asyncio
from typing import Any

from mcp import Client

from hr_screener.application.ports import SalaryLookup
from hr_screener.domain.salary import SalaryStatus

CALL_TIMEOUT_SECONDS = 60


# 예외 원인 추출: ExceptionGroup 안쪽의 첫 번째 실제 예외 이름 반환
def root_error_name(exc: BaseException) -> str:
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return type(exc).__name__


# 처우 조회 클라이언트: MCP 서버 호출 결과를 salary_check 형태로 반환 (실패 시 조회 실패 상태)
async def fetch_salary_check(
    server: Any,
    role: str,
    years_of_exp: float | None,
    expected_salary: int | None,
    timeout: float = CALL_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    try:
        async with asyncio.timeout(timeout):
            async with Client(server) as client:
                result = await client.call_tool(
                    "check_salary_band",
                    {
                        "role": role,
                        "years_of_exp": years_of_exp,
                        "expected_salary": expected_salary,
                    },
                )
        if result.is_error or result.structured_content is None:
            raise RuntimeError("처우 조회 응답 오류")
        return dict(result.structured_content)
    except Exception as exc:  # 연결 실패·시간 초과·응답 오류는 모두 조회 실패로 기록
        return {
            "status": SalaryStatus.LOOKUP_FAILED.value,
            "cap": None,
            "lookup_error": root_error_name(exc),
        }


# 동기 조회 어댑터 생성: 동기 노드에서 호출할 수 있도록 비동기 조회를 감싼 함수 반환
def make_sync_salary_lookup(
    server: Any, timeout: float = CALL_TIMEOUT_SECONDS
) -> SalaryLookup:
    def lookup(
        role: str, years_of_exp: float | None, expected_salary: int | None
    ) -> dict[str, Any]:
        return asyncio.run(
            fetch_salary_check(server, role, years_of_exp, expected_salary, timeout)
        )

    return lookup
