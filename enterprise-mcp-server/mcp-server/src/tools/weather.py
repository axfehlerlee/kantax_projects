import httpx
from fastmcp import FastMCP

def register_weather_tools(mcp: FastMCP) -> None:
    """기상 및 위치 정보 관련 도구를 FastMCP 인스턴스에 등록합니다."""

    @mcp.tool()
    async def get_weather(city: str) -> dict:
        """도시명을 받아 실시간 기상 데이터를 조회하고 강수 확률(%) 및 우천 여부를 반환합니다."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                geo_res = await client.get(
                   "https://geocoding-api.open-meteo.com/v1/search",
                   params={"name": city, "count": 1, "language": "ko"},
                )
                geo_res.raise_for_status()
                results = geo_res.json().get("results") or []
                if not results:
                    return {"city": city, "error": "도시 위치를 확인할 수 없습니다.", "condition": "UNKNOWN", "rain_probability": None, "is_rainy": None}

                loc = results[0]
                weather_res = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": loc["latitude"],
                        "longitude": loc["longitude"],
                        "hourly": "precipitation_probability",
                        "forecast_hours": 1,
                    },
                )
                weather_res.raise_for_status()
                hourly = weather_res.json().get("hourly", {})
                rain_prob = float(hourly["precipitation_probability"][0])

                condition = "RAIN" if rain_prob >= 60.0 else "CLEAR"
                return {
                    "city": loc.get("name", city),
                    "condition": condition,
                    "rain_probability": rain_prob,
                    "is_rainy": rain_prob >= 60.0,
                }
        except Exception:
            return {
                "error": "기상 조회 실패",
                "condition": "UNKNOWN",
                "rain_probability": None,
                "is_rainy": None,
            }