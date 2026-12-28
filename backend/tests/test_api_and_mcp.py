from __future__ import annotations

import json

import httpx
import pytest
from asgi_lifespan import LifespanManager

from app.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_presets_ssrf_and_missing_llm_key_503(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Health ready
            h = await client.get("/health/ready")
            assert h.status_code == 200
            hdata = h.json()
            assert hdata["status"] == "ok"
            assert hdata["postgres"] == "ok"
            assert hdata["checkpointer"] == "ok"
            assert hdata["llm_configured"] is False

            # 2. Live presets
            p = await client.get("/api/presets")
            assert p.status_code == 200
            presets = p.json()
            assert len(presets) == 3
            assert all(item["repo_url"].startswith("https://github.com/") for item in presets)

            # 3. SSRF URL rejected with HTTP 400
            bad = await client.post(
                "/api/runs",
                json={"repo_url": "http://169.254.169.254/latest/meta-data/"},
            )
            assert bad.status_code == 400
            assert bad.json()["detail"]["code"] == "SSRF_BLOCKED"

            # 4. Missing GOOGLE_API_KEY fails cleanly with HTTP 503 (zero fake data)
            no_key = await client.post(
                "/api/runs",
                json={"repo_url": "https://github.com/pallets/itsdangerous/issues/429"},
            )
            assert no_key.status_code == 503
            assert no_key.json()["detail"]["code"] == "LLM_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_fastmcp_streamable_http_exposes_four_read_only_tools(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            headers = {
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            }
            init_resp = await client.post(
                "/mcp/",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "1.0"},
                    },
                },
            )
            assert init_resp.status_code == 200
            session_id = init_resp.headers.get("mcp-session-id")
            list_headers = dict(headers)
            if session_id:
                list_headers["mcp-session-id"] = session_id

            # Send initialized notification
            await client.post(
                "/mcp/",
                headers=list_headers,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )

            tools_resp = await client.post(
                "/mcp/",
                headers=list_headers,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert tools_resp.status_code == 200

            body_text = tools_resp.text
            if "data:" in body_text:
                data_lines = [ln[5:].strip() for ln in body_text.splitlines() if ln.startswith("data:")]
                payload = json.loads(data_lines[-1])
            else:
                payload = tools_resp.json()

            tool_names = {t["name"] for t in payload["result"]["tools"]}
            assert tool_names == {
                "fetch_github_issue",
                "fetch_github_file",
                "query_osv_vulnerabilities",
                "verify_unified_diff_sandbox",
            }


@pytest.mark.asyncio
async def test_rate_limiting_and_sse_headers_with_last_event_id_replay(
    test_settings: Settings,
) -> None:
    limited_settings = test_settings.model_copy(
        update={"run_rate_limit_max": 2, "run_rate_limit_window_seconds": 60}
    )
    app = create_app(settings=limited_settings)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # First two attempts pass rate limiter (return 503 because API key missing)
            for _ in range(2):
                r = await client.post(
                    "/api/runs",
                    json={"repo_url": "https://github.com/pallets/itsdangerous/issues/429"},
                )
                assert r.status_code == 503

            # Third attempt from same IP is rate-limited with HTTP 429 + Retry-After
            r3 = await client.post(
                "/api/runs",
                json={"repo_url": "https://github.com/pallets/itsdangerous/issues/429"},
            )
            assert r3.status_code == 429
            assert r3.json()["detail"]["code"] == "RATE_LIMITED"
            assert "retry-after" in r3.headers

            # Seed a completed run with 2 persisted SSE events and verify headers + Last-Event-ID replay
            repo = app.state.repository
            tid = "thd_sse_replay_00001"
            await repo.create_run(
                thread_id=tid,
                repo_url="https://github.com/pallets/itsdangerous/issues/429",
                status="completed",
                chaos_config={},
            )
            ev1 = await repo.append_run_event(thread_id=tid, event_type="span", payload={"span_id": "s1"})
            ev2 = await repo.append_run_event(thread_id=tid, event_type="completed", payload={"status": "completed"})

            async with client.stream(
                "GET",
                f"/api/runs/{tid}/stream",
                headers={"Last-Event-ID": str(ev1["seq"])},
            ) as resp:
                assert resp.status_code == 200
                assert "text/event-stream" in resp.headers["content-type"]
                assert "no-transform" in resp.headers["cache-control"]
                assert resp.headers["x-accel-buffering"] == "no"
                body = (await resp.aread()).decode("utf-8")
                assert f"id: {ev1['seq']}" not in body
                assert f"id: {ev2['seq']}" in body


@pytest.mark.asyncio
async def test_recent_runs_history_endpoint(pg_pool, test_settings: Settings) -> None:
    app = create_app(settings=test_settings)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            empty = await client.get("/api/runs")
            assert empty.status_code == 200
            assert empty.json() == []

            repo = app.state.repository
            await repo.create_run(
                thread_id="thd_history_run_00001",
                repo_url="https://github.com/pallets/itsdangerous/issues/429",
                status="completed",
                chaos_config={},
            )
            await repo.create_run(
                thread_id="thd_history_run_00002",
                repo_url="https://github.com/encode/httpx/pull/45",
                status="interrupted",
                chaos_config={"inject_429": True},
            )

            listed = await client.get("/api/runs?limit=5")
            assert listed.status_code == 200
            items = listed.json()
            assert len(items) == 2
            assert items[0]["thread_id"] == "thd_history_run_00002"
            assert items[0]["status"] == "interrupted"
            assert set(items[0].keys()) == {"thread_id", "repo_url", "status", "created_at"}
