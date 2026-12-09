import asyncio
from pathlib import Path

from hr_screener.adapters.mcp.salary_server import create_server
from hr_screener.infrastructure.config import load_json

BANDS_PATH = Path(__file__).resolve().parents[4] / "fixtures" / "salary_bands.json"


# 서버 실행 진입점: Streamable HTTP, 로컬 주소에서만 수신
def main(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = create_server(load_json(BANDS_PATH))
    asyncio.run(server.run_streamable_http_async(host=host, port=port))


if __name__ == "__main__":
    main()
