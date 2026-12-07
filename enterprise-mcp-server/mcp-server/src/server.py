import os
from dotenv import load_dotenv
from fastmcp import FastMCP
from tools import register_all_tools

load_dotenv()

# FastMCP 인스턴스 생성
mcp = FastMCP("CommonMCPServer")

# 모듈화된 도메인 도구 등록
register_all_tools(mcp)

if __name__ == "__main__":
    port = int(os.getenv("MCP_PORT", 8001))
    host = os.getenv("MCP_HOST", "0.0.0.0")

    # Streamable HTTP (SSE) 모드로 구동
    mcp.run(transport="sse", host=host, port=port)