from typing import Any

from mcp.server.mcpserver import MCPServer

from hr_screener.domain.salary import check_salary, lookup_salary_cap


# 처우 조회 서버 빌더: 연봉 밴드 데이터로 조회 도구 하나를 등록
def create_server(bands: dict[str, Any]) -> MCPServer:
    server = MCPServer("salary-lookup")

    # 처우 조회 도구: 직무·연차의 연봉 상한 조회와 희망 연봉 부합 판정
    @server.tool()
    def check_salary_band(
        role: str,
        years_of_exp: float | None = None,
        expected_salary: int | None = None,
    ) -> dict[str, Any]:
        cap = lookup_salary_cap(role, years_of_exp, bands)
        status = check_salary(expected_salary, cap)
        return {
            "status": status.value,
            "cap": cap,
            "currency": bands["currency"],
            "period": bands["period"],
            "policy_version": bands["version"],
        }

    return server
