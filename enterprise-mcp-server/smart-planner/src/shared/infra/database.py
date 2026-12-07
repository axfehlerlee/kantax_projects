from asyncio import Lock
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from shared.core.config import settings
from shared.core.logger import get_logger


logger = get_logger(__name__)


class DatabaseManager:
    """PostgreSQL 연결 풀과 LangGraph 체크포인터 관리."""

    def __init__(self) -> None:
        self.db_url = settings.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
        self.pool: AsyncConnectionPool | None = None
        self._pool_lock = Lock()

    async def initialize(self) -> None:
        async with self._pool_lock:
            if self.pool is not None:
                return

            pool = AsyncConnectionPool(
                conninfo=self.db_url,
                min_size=1,
                max_size=20,
                open=False,
                kwargs={"autocommit": True, "row_factory": dict_row},
            )
            try:
                await pool.open(wait=True)
                async with pool.connection() as conn:
                    await self.get_checkpointer(conn).setup()
            except BaseException:
                await pool.close()
                raise

            self.pool = pool
            logger.info("PostgreSQL 체크포인트 초기화 완료")

    async def close(self) -> None:
        async with self._pool_lock:
            if self.pool is None:
                return
            await self.pool.close()
            self.pool = None
            logger.info("PostgreSQL 연결 풀 종료 완료")

    def get_checkpointer(self, conn: AsyncConnection[Any]) -> AsyncPostgresSaver:
        return AsyncPostgresSaver(conn)


db_manager = DatabaseManager()
