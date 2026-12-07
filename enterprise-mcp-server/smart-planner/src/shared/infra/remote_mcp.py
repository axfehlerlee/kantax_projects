from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp import ClientSession
from mcp.client.sse import sse_client

from shared.core.logger import get_logger


logger = get_logger(__name__)


class RemoteMCPSessionFactory:
    """공용 도구 서버의 MCP SSE 세션 관리."""

    @staticmethod
    @asynccontextmanager
    async def connect_sse(endpoint_url: str) -> AsyncIterator[ClientSession]:
        logger.debug("MCP SSE 세션 연결 시작")
        async with sse_client(url=endpoint_url) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                logger.debug("MCP SSE 세션 초기화 완료")
                yield session
