import os
from contextlib import asynccontextmanager

import psycopg
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver


StorageError = psycopg.Error


class ThreadBusy(Exception):
    pass


@asynccontextmanager
async def checkpoints():
    async with AsyncPostgresSaver.from_conn_string(os.environ["VOICE_MAIL_DATABASE_URL"]) as saver:
        await saver.setup()
        yield saver


@asynccontextmanager
async def thread_lock(thread_id: str):
    async with await psycopg.AsyncConnection.connect(os.environ["VOICE_MAIL_DATABASE_URL"]) as conn:
        query = await conn.execute(
            "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (thread_id,)
        )
        if not (await query.fetchone())[0]:
            raise ThreadBusy
        yield
