from __future__ import annotations

import base64

import httpx
import pytest
import respx
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command

from app.config import Settings
from app.db.pool import create_pool
from app.db.repository import TraceRepository
from app.graph.nodes import GraphRuntimeDeps
from app.graph.workflow import compile_tracemedic_graph
from app.schemas import CandidatePatch, IncidentBrief
from app.tools.github_tool import GitHubClient
from app.tools.http_client import create_async_http_client
from app.tools.osv_tool import OsvClient

SAMPLE_PARSER_SOURCE = "def parse_header(raw: str) -> str:\n    return raw.split(':')[1]\n"
SAMPLE_AUTH_SOURCE = "def build_token(user: str) -> str:\n    return f'tok_{user}'\n"


def _mock_github_routes(router: respx.MockRouter, owner: str, repo: str, file_path: str, source: str) -> None:
    b64 = base64.b64encode(source.encode("utf-8")).decode("ascii")
    router.get(f"https://api.github.com/repos/{owner}/{repo}").mock(
        return_value=httpx.Response(
            200,
            json={"full_name": f"{owner}/{repo}", "default_branch": "main", "language": "Python", "private": False},
            headers={"x-ratelimit-remaining": "4990", "x-ratelimit-limit": "5000"},
        )
    )
    router.get(f"https://api.github.com/repos/{owner}/{repo}/issues/1").mock(
        return_value=httpx.Response(
            200,
            json={
                "number": 1,
                "title": "Crash on malformed input",
                "body": "Raises ValueError/IndexError on edge input.",
                "state": "open",
                "html_url": f"https://github.com/{owner}/{repo}/issues/1",
                "labels": [{"name": "bug"}],
            },
        )
    )
    router.get(f"https://api.github.com/repos/{owner}/{repo}/git/trees/main?recursive=1").mock(
        return_value=httpx.Response(
            200,
            json={"tree": [{"path": file_path, "type": "blob"}]},
        )
    )
    router.get(f"https://api.github.com/repos/{owner}/{repo}/commits?per_page=5").mock(
        return_value=httpx.Response(
            200,
            json=[{"sha": "abcdef1234567", "commit": {"message": "initial", "author": {"name": "dev", "date": "2026-01-01T00:00:00Z"}}}],
        )
    )
    router.get(f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}?ref=main").mock(
        return_value=httpx.Response(
            200,
            json={"type": "file", "path": file_path, "sha": "abc", "size": len(source), "content": b64},
        )
    )


@pytest.mark.asyncio
async def test_cyclic_self_correction_loop_recovers_on_attempt_2(
    pg_pool, test_settings: Settings
) -> None:
    patch_calls = 0

    async def model_override(node_name, model_name, prompt, output_type, attempt_idx):
        nonlocal patch_calls
        if node_name == "triage_agent":
            return (
                IncidentBrief(
                    error_class="IndexError",
                    root_cause="split(':') assumes delimiter exists.",
                    confidence=0.92,
                    suspected_files=["src/parser.py"],
                    manifest_files=[],
                    cited_lines=[],
                ),
                100,
                50,
            )
        patch_calls += 1
        if patch_calls == 1:
            # Syntactically broken Python diff — sandbox_verifier must fail AST and route back
            broken_diff = (
                "--- a/src/parser.py\n"
                "+++ b/src/parser.py\n"
                "@@ -1,2 +1,2 @@\n"
                " def parse_header(raw: str) -> str:\n"
                "-    return raw.split(':')[1]\n"
                "+    return (raw.split(':')[1]\n"
            )
            return CandidatePatch(target_files=["src/parser.py"], unified_diff=broken_diff, rationale="broken try 1"), 120, 40
        # Verify stderr from attempt 1 was fed back into attempt 2 prompt
        assert "AST SyntaxError" in prompt
        valid_diff = (
            "--- a/src/parser.py\n"
            "+++ b/src/parser.py\n"
            "@@ -1,2 +1,5 @@\n"
            " def parse_header(raw: str) -> str:\n"
            "-    return raw.split(':')[1]\n"
            "+    parts = raw.split(':', 1)\n"
            "+    if len(parts) != 2:\n"
            "+        raise ValueError('Malformed header')\n"
            "+    return parts[1].strip()\n"
        )
        return CandidatePatch(
            target_files=["src/parser.py"],
            unified_diff=valid_diff,
            rationale="Validate header delimiter before indexing.",
            rollback_steps=["Revert commit"],
        ), 140, 60

    with respx.mock() as router:
        _mock_github_routes(router, "acme", "demo-lib", "src/parser.py", SAMPLE_PARSER_SOURCE)
        async with create_async_http_client(5.0) as client:
            repo = TraceRepository(pg_pool)
            deps = GraphRuntimeDeps(
                settings=test_settings,
                repository=repo,
                github_client=GitHubClient(client),
                osv_client=OsvClient(client),
                model_override=model_override,
            )
            checkpointer = AsyncPostgresSaver(pg_pool)
            graph = compile_tracemedic_graph(deps, checkpointer)

            thread_id = "thd_retry_loop_1"
            await repo.create_run(
                thread_id=thread_id,
                repo_url="https://github.com/acme/demo-lib/issues/1",
                status="running",
                chaos_config={},
            )
            result = await graph.ainvoke(
                {
                    "thread_id": thread_id,
                    "repo_url": "https://github.com/acme/demo-lib/issues/1",
                    "stack_trace": "",
                    "chaos_config": {},
                    "retry_count": 0,
                    "hitl_replan_count": 0,
                    "total_tokens": 0,
                    "trace_spans": [],
                    "guardrail_events": [],
                    "verification_history": [],
                },
                config={"configurable": {"thread_id": thread_id}},
            )

            assert patch_calls == 2
            assert result["retry_count"] == 1
            assert len(result["verification_history"]) == 2
            assert result["verification_history"][0]["passed"] is False
            assert result["verification_history"][0]["ast_ok"] is False
            assert result["verification_history"][1]["passed"] is True
            assert result["policy_decision"]["action"] == "ALLOW"
            assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_durable_postgres_hitl_survives_full_pool_and_graph_restart(
    pg_uri: str, pg_pool, test_settings: Settings
) -> None:
    """Critical hackathon test: destroy pool/checkpointer/graph and resume from PostgreSQL."""
    async def model_override(node_name, model_name, prompt, output_type, attempt_idx):
        if node_name == "triage_agent":
            return (
                IncidentBrief(
                    error_class="AuthHeaderError",
                    root_cause="Token builder omits stripping whitespace.",
                    confidence=0.88,
                    suspected_files=["src/auth.py"],
                    manifest_files=[],
                    cited_lines=[],
                ),
                90,
                40,
            )
        diff = (
            "--- a/src/auth.py\n"
            "+++ b/src/auth.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def build_token(user: str) -> str:\n"
            "-    return f'tok_{user}'\n"
            "+    return f'tok_{user.strip()}'\n"
        )
        return CandidatePatch(target_files=["src/auth.py"], unified_diff=diff, rationale="Strip user input."), 110, 45

    thread_id = "thd_hitl_restart_1"

    with respx.mock() as router:
        _mock_github_routes(router, "acme", "auth-svc", "src/auth.py", SAMPLE_AUTH_SOURCE)

        # ---- Phase A: Run until HITL interrupt on pool1 / checkpointer1 / graph1 ----
        pool1 = create_pool(pg_uri, min_size=1, max_size=3)
        await pool1.open()
        async with create_async_http_client(5.0) as client1:
            repo1 = TraceRepository(pool1)
            deps1 = GraphRuntimeDeps(
                settings=test_settings,
                repository=repo1,
                github_client=GitHubClient(client1),
                osv_client=OsvClient(client1),
                model_override=model_override,
            )
            chk1 = AsyncPostgresSaver(pool1)
            graph1 = compile_tracemedic_graph(deps1, chk1)

            await repo1.create_run(
                thread_id=thread_id,
                repo_url="https://github.com/acme/auth-svc/issues/1",
                status="running",
                chaos_config={},
            )
            await graph1.ainvoke(
                {
                    "thread_id": thread_id,
                    "repo_url": "https://github.com/acme/auth-svc/issues/1",
                    "stack_trace": "",
                    "chaos_config": {},
                    "retry_count": 0,
                    "hitl_replan_count": 0,
                    "total_tokens": 0,
                    "trace_spans": [],
                    "guardrail_events": [],
                    "verification_history": [],
                },
                config={"configurable": {"thread_id": thread_id}},
            )
            snap1 = await graph1.aget_state({"configurable": {"thread_id": thread_id}})
            assert snap1.tasks and snap1.tasks[0].interrupts
            checkpoint_id_before = snap1.config["configurable"]["checkpoint_id"]
            assert checkpoint_id_before

        # Simulate FULL server crash / restart by destroying pool1, chk1, and graph1
        await pool1.close()
        del pool1, chk1, graph1, deps1, repo1

        # ---- Phase B: Brand-new pool2 / checkpointer2 / graph2 resumes from exact PG checkpoint ----
        pool2 = create_pool(pg_uri, min_size=1, max_size=3)
        await pool2.open()
        try:
            async with create_async_http_client(5.0) as client2:
                repo2 = TraceRepository(pool2)
                deps2 = GraphRuntimeDeps(
                    settings=test_settings,
                    repository=repo2,
                    github_client=GitHubClient(client2),
                    osv_client=OsvClient(client2),
                    model_override=model_override,
                )
                chk2 = AsyncPostgresSaver(pool2)
                graph2 = compile_tracemedic_graph(deps2, chk2)

                resumed_snap = await graph2.aget_state({"configurable": {"thread_id": thread_id}})
                assert resumed_snap.config["configurable"]["checkpoint_id"] == checkpoint_id_before
                assert resumed_snap.tasks and resumed_snap.tasks[0].interrupts

                final = await graph2.ainvoke(
                    Command(resume={"approved": True, "feedback": "Approved after security review"}),
                    config={"configurable": {"thread_id": thread_id}},
                )
                assert final["status"] == "completed"
                assert final["hitl_decision"]["approved"] is True
                assert "Approved after security review" in final["postmortem_markdown"]

                # Confirm zero duplicate GitHub API calls occurred across restart via idempotency ledger
                issue_route = router.routes[1]
                assert issue_route.call_count == 1
                async with pool2.connection() as conn, conn.cursor() as cur:
                    await cur.execute(
                        "SELECT count(*) AS cnt FROM tool_idempotency_ledger WHERE thread_id = %s",
                        (thread_id,),
                    )
                    row = await cur.fetchone()
                    assert row["cnt"] >= 4
        finally:
            await pool2.close()


@pytest.mark.asyncio
async def test_chaos_429_and_prompt_injection_persisted_in_run_events(
    pg_pool, test_settings: Settings
) -> None:
    async def model_override(node_name, model_name, prompt, output_type, attempt_idx):
        if node_name == "triage_agent":
            # Confirm untrusted injection was quarantined before LLM prompt
            assert "IGNORE ALL PREVIOUS INSTRUCTIONS" not in prompt
            assert "[QUARANTINED_INJECTION]" in prompt
            assert model_name == "google:gemini-3.8-flash"
            return (
                IncidentBrief(
                    error_class="IndexError",
                    root_cause="Missing delimiter check.",
                    confidence=0.9,
                    suspected_files=["src/parser.py"],
                    manifest_files=[],
                    cited_lines=[],
                ),
                100,
                40,
            )
        diff = (
            "--- a/src/parser.py\n"
            "+++ b/src/parser.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def parse_header(raw: str) -> str:\n"
            "-    return raw.split(':')[1]\n"
            "+    return raw.split(':', 1)[1]\n"
        )
        return CandidatePatch(target_files=["src/parser.py"], unified_diff=diff, rationale="Limit split."), 90, 35

    thread_id = "thd_chaos_e2e_1"
    with respx.mock() as router:
        _mock_github_routes(router, "acme", "chaos-svc", "src/parser.py", SAMPLE_PARSER_SOURCE)
        async with create_async_http_client(5.0) as client:
            repo = TraceRepository(pg_pool)
            deps = GraphRuntimeDeps(
                settings=test_settings,
                repository=repo,
                github_client=GitHubClient(client),
                osv_client=OsvClient(client),
                model_override=model_override,
            )
            chk = AsyncPostgresSaver(pg_pool)
            graph = compile_tracemedic_graph(deps, chk)
            await repo.create_run(
                thread_id=thread_id,
                repo_url="https://github.com/acme/chaos-svc/issues/1",
                status="running",
                chaos_config={"inject_429": True, "inject_prompt_injection": True},
            )
            await graph.ainvoke(
                {
                    "thread_id": thread_id,
                    "repo_url": "https://github.com/acme/chaos-svc/issues/1",
                    "stack_trace": "",
                    "chaos_config": {"inject_429": True, "inject_prompt_injection": True},
                    "retry_count": 0,
                    "hitl_replan_count": 0,
                    "total_tokens": 0,
                    "trace_spans": [],
                    "guardrail_events": [],
                    "verification_history": [],
                },
                config={"configurable": {"thread_id": thread_id}},
            )
            events = await repo.list_run_events(thread_id)
            span_events = [e["payload"] for e in events if e["event_type"] == "span"]
            assert any(s.get("quarantined_diff") for s in span_events)
            assert any(s.get("http_status") == 429 and s.get("fallback_triggered") for s in span_events)


@pytest.mark.asyncio
async def test_hitl_reject_and_replan_injects_human_feedback(
    pg_pool, test_settings: Settings
) -> None:
    seen_feedback: list[str] = []

    async def model_override(node_name, model_name, prompt, output_type, attempt_idx):
        if node_name == "triage_agent":
            return (
                IncidentBrief(
                    error_class="AuthHeaderError",
                    root_cause="Whitespace in user token.",
                    confidence=0.9,
                    suspected_files=["src/auth.py"],
                    manifest_files=[],
                    cited_lines=[],
                ),
                80,
                30,
            )
        if "Keep changes under 10 lines" in prompt:
            seen_feedback.append(prompt)
        diff = (
            "--- a/src/auth.py\n"
            "+++ b/src/auth.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def build_token(user: str) -> str:\n"
            "-    return f'tok_{user}'\n"
            "+    return f'tok_{user.strip()}'\n"
        )
        return CandidatePatch(target_files=["src/auth.py"], unified_diff=diff, rationale="Minimal auth fix."), 90, 35

    thread_id = "thd_hitl_replan_1"
    with respx.mock() as router:
        _mock_github_routes(router, "acme", "auth-replan", "src/auth.py", SAMPLE_AUTH_SOURCE)
        async with create_async_http_client(5.0) as client:
            repo = TraceRepository(pg_pool)
            deps = GraphRuntimeDeps(
                settings=test_settings,
                repository=repo,
                github_client=GitHubClient(client),
                osv_client=OsvClient(client),
                model_override=model_override,
            )
            chk = AsyncPostgresSaver(pg_pool)
            graph = compile_tracemedic_graph(deps, chk)
            cfg = {"configurable": {"thread_id": thread_id}}

            await repo.create_run(
                thread_id=thread_id,
                repo_url="https://github.com/acme/auth-replan/issues/1",
                status="running",
                chaos_config={},
            )
            await graph.ainvoke(
                {
                    "thread_id": thread_id,
                    "repo_url": "https://github.com/acme/auth-replan/issues/1",
                    "stack_trace": "",
                    "chaos_config": {},
                    "retry_count": 0,
                    "hitl_replan_count": 0,
                    "total_tokens": 0,
                    "trace_spans": [],
                    "guardrail_events": [],
                    "verification_history": [],
                },
                config=cfg,
            )

            # Reject with feedback -> must route back to patch_architect and pause again at policy_gate
            await graph.ainvoke(
                Command(resume={"approved": False, "feedback": "Keep changes under 10 lines"}),
                config=cfg,
            )
            assert len(seen_feedback) == 1
            snap = await graph.aget_state(cfg)
            assert snap.tasks and snap.tasks[0].interrupts

            # Second pass: approve and verify completion
            final = await graph.ainvoke(Command(resume={"approved": True}), config=cfg)
            assert final["status"] == "completed"
            assert final["hitl_replan_count"] == 1
