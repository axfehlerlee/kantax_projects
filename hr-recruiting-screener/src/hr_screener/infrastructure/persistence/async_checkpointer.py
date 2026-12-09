from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import psycopg
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application.ports import RunStore
from hr_screener.infrastructure.persistence.postgres_store import PostgresRunStore


# 비동기 런타임 자원 보관함: lifespan에서 생성한 체크포인터와 저장소의 수명을 관리
@dataclass
class AsyncRuntime:
    checkpointer: Any = None
    store: RunStore | None = None


# FastAPI lifespan 생성기: DB 주소가 있으면 AsyncPostgresSaver·PostgresRunStore, 없으면 메모리 대체 초기화
def create_async_lifespan(database_url: str | None, runtime: AsyncRuntime):
    @asynccontextmanager
    async def lifespan(app: Any):
        if database_url:
            pool = AsyncConnectionPool(
                conninfo=database_url,
                open=False,
                kwargs={"autocommit": True, "prepare_threshold": 0},
            )
            sync_conn = psycopg.connect(database_url, autocommit=False)
            try:
                async with pool:
                    saver = AsyncPostgresSaver(pool)
                    await saver.setup()
                    store = PostgresRunStore(sync_conn)
                    store.init_schema()
                    runtime.checkpointer = saver
                    runtime.store = store
                    app.state.checkpointer = saver
                    app.state.run_store = store
                    yield
            finally:
                sync_conn.close()
                runtime.checkpointer = None
                runtime.store = None
        else:
            saver = InMemorySaver()
            store = MemoryRunStore()
            runtime.checkpointer = saver
            runtime.store = store
            app.state.checkpointer = saver
            app.state.run_store = store
            try:
                yield
            finally:
                runtime.checkpointer = None
                runtime.store = None

    return lifespan
