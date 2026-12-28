from __future__ import annotations

import httpx
import pytest
import respx

from app.agents.llm_router import Chaos429Tracker, run_agent_with_fallback
from app.schemas import IncidentBrief
from app.tools.http_client import (
    ChaosTimeoutTracker,
    create_async_http_client,
    execute_idempotent_tool,
    request_with_retry,
)


@pytest.mark.asyncio
async def test_chaos_429_triggers_backoff_and_model_fallback() -> None:
    warnings: list[tuple[str, int | None, int, str]] = []
    calls: list[str] = []

    async def fake_model(node_name, model_name, prompt, output_type, attempt_idx):
        calls.append(model_name)
        return (
            IncidentBrief(
                error_class="IndexError",
                root_cause="Missing delimiter validation before index access.",
                confidence=0.91,
                suspected_files=["src/parser.py"],
                manifest_files=[],
                cited_lines=[],
            ),
            120,
            64,
        )

    async def on_warn(msg: str, status_code: int | None, retry_attempt: int, model_name: str) -> None:
        warnings.append((msg, status_code, retry_attempt, model_name))

    tracker = Chaos429Tracker()
    outcome = await run_agent_with_fallback(
        output_type=IncidentBrief,
        system_prompt="sys",
        user_prompt="usr",
        primary_model="google:gemini-4-hydrogen",
        fallback_model="google:gemini-3.8-flash",
        thread_id="thd_chaos_429",
        node_name="triage_agent",
        inject_429=True,
        chaos_tracker=tracker,
        on_warning_event=on_warn,
        model_override=fake_model,
    )

    assert outcome.fallback_triggered is True
    assert outcome.retry_attempts == 1
    assert outcome.model_used == "google:gemini-3.8-flash"
    assert outcome.total_tokens == 184
    assert calls == ["google:gemini-3.8-flash"]
    assert len(warnings) == 1
    assert warnings[0][1] == 429


@pytest.mark.asyncio
async def test_chaos_tool_timeout_retries_and_idempotency_ledger_hits(repository) -> None:
    retry_events: list[tuple[int, str]] = []
    tracker = ChaosTimeoutTracker()
    url = "https://api.github.com/repos/pallets/itsdangerous"

    with respx.mock(assert_all_called=True) as router:
        route = router.get(url).mock(
            return_value=httpx.Response(200, json={"full_name": "pallets/itsdangerous", "default_branch": "main"})
        )

        async def on_retry(attempt: int, reason: str, http_status: int | None) -> None:
            retry_events.append((attempt, reason))

        async with create_async_http_client(5.0) as client:
            async def real_call():
                resp, retries = await request_with_retry(
                    client,
                    "GET",
                    url,
                    tool_name="github_api",
                    thread_id="thd_idem_1",
                    inject_timeout=True,
                    timeout_tracker=tracker,
                    base_delay_s=0.01,
                    on_retry_event=on_retry,
                )
                return resp.json(), resp.status_code, retries

            # First call: Chaos timeout fires once -> retries -> succeeds -> stored in PG ledger
            res1, key1, dedup1, status1, retries1 = await execute_idempotent_tool(
                repository=repository,
                thread_id="thd_idem_1",
                node_name="intake_sanitizer",
                tool_name="fetch_repo_metadata",
                args={"owner": "pallets", "repo": "itsdangerous"},
                call=real_call,
            )
            assert dedup1 == "MISS"
            assert status1 == 200
            assert retries1 == 1
            assert len(retry_events) == 1
            assert "timeout" in retry_events[0][1].lower()
            assert res1["full_name"] == "pallets/itsdangerous"
            assert route.call_count == 1

            # Second identical call: PostgreSQL idempotency HIT with zero extra HTTP calls
            res2, key2, dedup2, status2, retries2 = await execute_idempotent_tool(
                repository=repository,
                thread_id="thd_idem_1",
                node_name="intake_sanitizer",
                tool_name="fetch_repo_metadata",
                args={"owner": "pallets", "repo": "itsdangerous"},
                call=real_call,
            )
            assert key2 == key1
            assert dedup2 == "HIT"
            assert status2 == 200
            assert retries2 == 0
            assert res2 == res1
            assert route.call_count == 1
