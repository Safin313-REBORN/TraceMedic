from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Any

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

MAX_EVENT_PAYLOAD_BYTES = 16384


def _bound_payload_size(payload: dict[str, Any]) -> dict[str, Any]:
    encoded = json.dumps(payload, default=str)
    if len(encoded.encode("utf-8")) <= MAX_EVENT_PAYLOAD_BYTES:
        return json.loads(encoded)
    # Trim oversized string fields cleanly so run_events never bloats PostgreSQL or SSE.
    bounded = json.loads(encoded)
    def _trim(val: Any) -> Any:
        if isinstance(val, str) and len(val) > 2048:
            return val[:2048] + "...[truncated]"
        if isinstance(val, dict):
            return {k: _trim(v) for k, v in val.items()}
        if isinstance(val, list):
            return [_trim(x) for x in val[:50]]
        return val
    return _trim(bounded)
class EventBroadcaster:
    """In-memory pub/sub fan-out paired with PostgreSQL run_events persistence."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, thread_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers[thread_id].add(queue)
        return queue

    def unsubscribe(self, thread_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(thread_id)
        if not subs:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(thread_id, None)

    async def publish(self, thread_id: str, event: dict[str, Any]) -> None:
        subs = list(self._subscribers.get(thread_id, ()))
        for queue in subs:
            await queue.put(event)


class TraceRepository:
    def __init__(self, pool: AsyncConnectionPool, broadcaster: EventBroadcaster | None = None) -> None:
        self.pool = pool
        self.broadcaster = broadcaster or EventBroadcaster()

    async def get_idempotent_result(self, idempotency_key: str) -> dict[str, Any] | None:
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                    SELECT idempotency_key, status_code, response_json
                    FROM tool_idempotency_ledger
                    WHERE idempotency_key = %s
                    """,
                (idempotency_key,),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def save_idempotent_result(
        self,
        *,
        idempotency_key: str,
        thread_id: str,
        node_name: str,
        tool_name: str,
        status_code: int | None,
        response_json: Any,
    ) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                """
                INSERT INTO tool_idempotency_ledger
                    (idempotency_key, thread_id, node_name, tool_name, status_code, response_json)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (idempotency_key) DO NOTHING
                """,
                (
                    idempotency_key,
                    thread_id,
                    node_name,
                    tool_name,
                    status_code,
                    Jsonb(response_json),
                ),
            )

    async def create_run(self, *, thread_id: str, repo_url: str, status: str, chaos_config: dict[str, Any]) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                """
                INSERT INTO run_metadata (thread_id, repo_url, status, chaos_config)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (thread_id) DO UPDATE SET
                    status = EXCLUDED.status,
                    updated_at = now()
                """,
                (thread_id, repo_url, status, Jsonb(chaos_config)),
            )

    async def update_run_status(self, thread_id: str, status: str) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(
                """
                UPDATE run_metadata
                SET status = %s, updated_at = now()
                WHERE thread_id = %s
                """,
                (status, thread_id),
            )

    async def claim_resume_slot(self, thread_id: str) -> bool:
        """Atomically transition interrupted -> resuming to prevent concurrent double-resume."""
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                UPDATE run_metadata
                SET status = 'resuming', updated_at = now()
                WHERE thread_id = %s AND status = 'interrupted'
                RETURNING thread_id
                """,
                (thread_id,),
            )
            row = await cur.fetchone()
            return row is not None

    async def get_run_metadata(self, thread_id: str) -> dict[str, Any] | None:
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                    SELECT thread_id, repo_url, status, chaos_config, created_at, updated_at
                    FROM run_metadata
                    WHERE thread_id = %s
                    """,
                (thread_id,),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def list_recent_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        safe_limit = max(1, min(limit, 50))
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                SELECT thread_id, repo_url, status, created_at
                FROM run_metadata
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (safe_limit,),
            )
            rows = await cur.fetchall()
            return [
                {
                    "thread_id": r["thread_id"],
                    "repo_url": r["repo_url"],
                    "status": r["status"],
                    "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
                }
                for r in rows
            ]

    async def append_run_event(self, *, thread_id: str, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        safe_payload = _bound_payload_size(payload)
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                    INSERT INTO run_events (thread_id, event_type, payload)
                    VALUES (%s, %s, %s)
                    RETURNING seq, thread_id, event_type, payload, created_at
                    """,
                (thread_id, event_type, Jsonb(safe_payload)),
            )
            row = await cur.fetchone()
            event = {
                "seq": int(row["seq"]),
                "thread_id": row["thread_id"],
                "event_type": row["event_type"],
                "payload": row["payload"],
                "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
            }
        await self.broadcaster.publish(thread_id, event)
        return event

    async def list_run_events(self, thread_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                    SELECT seq, thread_id, event_type, payload, created_at
                    FROM run_events
                    WHERE thread_id = %s AND seq > %s
                    ORDER BY seq ASC
                    """,
                (thread_id, after_seq),
            )
            rows = await cur.fetchall()
            return [
                {
                    "seq": int(r["seq"]),
                    "thread_id": r["thread_id"],
                    "event_type": r["event_type"],
                    "payload": r["payload"],
                    "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
                }
                for r in rows
            ]
