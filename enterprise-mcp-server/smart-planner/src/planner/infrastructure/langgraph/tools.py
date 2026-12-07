import json
from langchain_core.tools import tool
from pydantic import BaseModel, Field
from shared.core.config import settings
from shared.infra.remote_mcp import RemoteMCPSessionFactory

class BudgetToolInput(BaseModel):
    expenses: list[dict] = Field(description="일정 항목 및 비용 목록 [{'name': str, 'cost': float}]")
    limit: float = Field(description="최대 가용 예산 한도")

@tool("evaluate_budget_tool", args_schema=BudgetToolInput)
async def evaluate_budget_tool(expenses: list[dict], limit: float) -> dict:
    """원격 공용 FastMCP 서버를 호출하여 일정 항목별 비용 합산 및 예산 초과 여부를 정산합니다."""
    async with RemoteMCPSessionFactory.connect_sse(settings.REMOTE_MCP_SSE_URL) as session:
        result = await session.call_tool(
            name="evaluate_budget",
            arguments={"expenses": expenses, "limit": limit},
        )
        return json.loads(result.content[0].text)

class WeatherToolInput(BaseModel):
    city: str = Field(description="기상 정보를 조회할 도시명 (예: Seoul, Gangneung)")

@tool("get_weather_mcp_tool", args_schema=WeatherToolInput)
async def get_weather_mcp_tool(city: str) -> dict:
    """원격 공용 FastMCP 서버를 호출하여 실시간 강수 확률 및 날씨 상태를 조회합니다."""
    async with RemoteMCPSessionFactory.connect_sse(settings.REMOTE_MCP_SSE_URL) as session:
        result = await session.call_tool(
            name="get_weather",
            arguments={"city": city},
        )
        return json.loads(result.content[0].text)

PLANNER_MCP_TOOLS = [evaluate_budget_tool, get_weather_mcp_tool]