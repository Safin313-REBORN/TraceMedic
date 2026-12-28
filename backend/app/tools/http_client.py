from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypeVar
from urllib.parse import urlparse

import httpx

from app.db.repository import TraceRepository
from app.security.ssrf import SSRFViolationError

ALLOWED_REDIRECT_HOSTS = frozenset({"api.github.com", "raw.githubusercontent.com", "api.osv.dev"})

T = TypeVar("T")


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def compute_idempotency_key(thread_id: str, node_name: str, tool_name: str, args: dict[str, Any]) -> str:
    raw = f"{thread_id}:{node_name}:{tool_name}:{canonical_json(args)}"
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


class CircuitBreakerOpenError(RuntimeError):
    pass


class CircuitBreaker:
    """Simple per-tool circuit breaker to stop hammering failing upstreams."""

    def __init__(self, failure_threshold: int = 5, reset_timeout_s: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.reset_timeout_s = reset_timeout_s
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}

    def check(self, tool_name: str) -> None:
        opened = self._opened_at.get(tool_name)
        if opened is None:
            return
        if time.monotonic() - opened >= self.reset_timeout_s:
            # Half-open: allow one probe call
            self._opened_at.pop(tool_name, None)
            self._failures[tool_name] = 0
            return
        raise CircuitBreakerOpenError(f"Circuit breaker open for tool '{tool_name}'.")

    def record_success(self, tool_name: str) -> None:
        self._failures[tool_name] = 0
        self._opened_at.pop(tool_name, None)

    def record_failure(self, tool_name: str) -> None:
        count = self._failures.get(tool_name, 0) + 1
        self._failures[tool_name] = count
        if count >= self.failure_threshold:
            self._opened_at[tool_name] = time.monotonic()


class ChaosTimeoutTracker:
    """Tracks one-shot chaos timeout injection per thread_id."""

    def __init__(self) -> None:
        self._fired: set[str] = set()

    def should_inject(self, thread_id: str, enabled: bool) -> bool:
        if not enabled or thread_id in self._fired:
            return False
        self._fired.add(thread_id)
        return True

    def clear(self, thread_id: str) -> None:
        self._fired.discard(thread_id)


def create_async_http_client(timeout_seconds: float = 15.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_seconds, connect=min(8.0, timeout_seconds)),
        follow_redirects=False,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    )


async def request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    tool_name: str,
    thread_id: str = "global",
    inject_timeout: bool = False,
    timeout_tracker: ChaosTimeoutTracker | None = None,
    circuit_breaker: CircuitBreaker | None = None,
    max_attempts: int = 3,
    base_delay_s: float = 0.25,
    on_retry_event: Callable[[int, str, int | None], Awaitable[None]] | None = None,
    **kwargs: Any,
) -> tuple[httpx.Response, int]:
    """Execute HTTP request with timeout, circuit breaker, chaos hook, and jittered backoff.

    Returns (response, retry_count).
    """
    if circuit_breaker:
        circuit_breaker.check(tool_name)

    last_exc: Exception | None = None
    retry_count = 0

    for attempt in range(max_attempts):
        try:
            if timeout_tracker and timeout_tracker.should_inject(thread_id, inject_timeout):
                raise httpx.TimeoutException("Chaos Mode: simulated upstream tool timeout")

            resp = await client.request(method, url, **kwargs)
            if resp.status_code in {301, 302, 303, 307, 308}:
                location = resp.headers.get("location", "")
                loc_parsed = urlparse(location)
                loc_host = (loc_parsed.hostname or "").lower()
                if loc_parsed.scheme != "https" or loc_host not in ALLOWED_REDIRECT_HOSTS:
                    raise SSRFViolationError(
                        f"SSRF Guardrail: Blocked untrusted redirect to '{location[:120]}'.",
                        code="SSRF_REDIRECT_BLOCKED",
                    )
                raise SSRFViolationError(
                    "SSRF Guardrail: Automatic redirect following is disabled.",
                    code="SSRF_REDIRECT_BLOCKED",
                )
            if resp.status_code in {429, 502, 503, 504} and attempt < max_attempts - 1:
                retry_count += 1
                if on_retry_event:
                    await on_retry_event(retry_count, f"HTTP {resp.status_code}", resp.status_code)
                delay = base_delay_s * (2**attempt) + random.uniform(0.02, 0.12)
                await asyncio.sleep(delay)
                continue

            if circuit_breaker:
                if resp.status_code >= 500:
                    circuit_breaker.record_failure(tool_name)
                else:
                    circuit_breaker.record_success(tool_name)
            return resp, retry_count

        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if circuit_breaker:
                circuit_breaker.record_failure(tool_name)
            if attempt < max_attempts - 1:
                retry_count += 1
                if on_retry_event:
                    await on_retry_event(retry_count, str(exc), None)
                delay = base_delay_s * (2**attempt) + random.uniform(0.02, 0.12)
                await asyncio.sleep(delay)
                continue
            raise

    if last_exc:
        raise last_exc
    raise RuntimeError(f"Request to {url} failed unexpectedly.")


async def execute_idempotent_tool(
    *,
    repository: TraceRepository | None,
    thread_id: str,
    node_name: str,
    tool_name: str,
    args: dict[str, Any],
    call: Callable[[], Awaitable[tuple[Any, int | None, int]]],
) -> tuple[Any, str, Literal["MISS", "HIT"], int | None, int]:
    """Check PostgreSQL tool_idempotency_ledger before executing an external tool.

    `call` returns `(json_serializable_result, http_status, retry_count)`.
    Returns `(result, idempotency_key, dedup_status, http_status, retry_count)`.
    """
    key = compute_idempotency_key(thread_id, node_name, tool_name, args)

    if repository is not None:
        cached = await repository.get_idempotent_result(key)
        if cached is not None:
            return cached["response_json"], key, "HIT", cached.get("status_code"), 0

    result, status_code, retry_count = await call()

    if repository is not None:
        await repository.save_idempotent_result(
            idempotency_key=key,
            thread_id=thread_id,
            node_name=node_name,
            tool_name=tool_name,
            status_code=status_code,
            response_json=result,
        )

    return result, key, "MISS", status_code, retry_count
