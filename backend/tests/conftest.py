from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator, Iterator

import pgserver
import pytest
import pytest_asyncio
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.config import Settings
from app.db.pool import create_pool, init_app_schema
from app.db.repository import TraceRepository


@pytest.fixture(scope="session")
def pg_uri() -> Iterator[str]:
    external = os.environ.get("TEST_DATABASE_URL")
    if external:
        yield external.replace("postgres://", "postgresql://", 1)
        return
    with (
        tempfile.TemporaryDirectory(prefix="tracemedic_pg_test_") as datadir,
        pgserver.get_server(datadir, cleanup_mode="delete") as srv,
    ):
        yield srv.get_uri()


@pytest.fixture
def test_settings(pg_uri: str) -> Settings:
    return Settings(
        database_url=pg_uri,
        google_api_key=None,
        gemini_api_key=None,
        github_token=None,
        tracemedic_fast_model="google:gemini-4-hydrogen",
        tracemedic_reasoning_model="google:gemini-4-hydrogen",
        tracemedic_fallback_model="google:gemini-3.8-flash",
        langgraph_strict_msgpack=True,
        max_patch_retries=3,
        max_run_tokens=25000,
        max_diff_lines=40,
        http_timeout_seconds=5.0,
    )


@pytest_asyncio.fixture
async def pg_pool(pg_uri: str) -> AsyncIterator:
    pool = create_pool(pg_uri, min_size=1, max_size=5)
    await pool.open()
    await init_app_schema(pool)
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()
    # Clean tables before each test for deterministic isolation
    async with pool.connection() as conn:
        await conn.execute(
            "TRUNCATE TABLE tool_idempotency_ledger, run_metadata, run_events RESTART IDENTITY CASCADE"
        )
    yield pool
    await pool.close()


@pytest_asyncio.fixture
async def repository(pg_pool) -> TraceRepository:
    return TraceRepository(pg_pool)
