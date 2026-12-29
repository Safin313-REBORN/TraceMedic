from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

# Enforce strict msgpack deserialization BEFORE importing AsyncPostgresSaver.
os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from psycopg import Error as PsycopgError

from app.agents.llm_router import Chaos429Tracker, ModelOverrideFn, TokenBudgetExceededError
from app.config import Settings, get_settings
from app.db.pool import create_pool, init_app_schema
from app.db.repository import TraceRepository
from app.graph.nodes import GraphRuntimeDeps
from app.graph.workflow import compile_tracemedic_graph
from app.presets import LIVE_PRESETS
from app.schemas import (
    ChaosConfig,
    DagNodeState,
    GitHubRateLimit,
    HealthReadyResponse,
    InterruptPayload,
    PresetItem,
    ResumeRequest,
    RunCreateRequest,
    RunCreateResponse,
    RunSnapshot,
    RunSummaryItem,
    StructuredError,
)
from app.security.redactor import install_secret_redacting_log_filter, redact_secrets
from app.security.sanitizer import sanitize_untrusted_text
from app.security.ssrf import SSRFViolationError, validate_github_url
from app.tools.github_tool import GitHubApiError, GitHubClient
from app.tools.http_client import ChaosTimeoutTracker, create_async_http_client
from app.tools.mcp_server import mcp_http_app
from app.tools.osv_tool import OsvClient

logger = logging.getLogger(__name__)
TERMINAL_EVENTS = {"completed", "interrupted", "blocked", "failed", "cancelled"}
THREAD_ID_RE = re.compile(r"^thd_[A-Za-z0-9_-]{16,40}$")


def _generate_thread_id() -> str:
    return f"thd_{secrets.token_urlsafe(18)}"


def _validate_thread_id(thread_id: str) -> None:
    if not THREAD_ID_RE.match(thread_id):
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_THREAD_ID", "message": "Malformed thread_id."},
        )


class IpRateLimiter:
    """Lightweight sliding-window per-IP rate limiter protecting LLM/API/MCP quotas."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client_ip: str) -> int | None:
        """Return Retry-After seconds if rate-limited, otherwise None."""
        if self.max_requests <= 0 or self.window_seconds <= 0:
            return None
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[client_ip]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
            return retry_after
        bucket.append(now)
        return None


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"


def _initial_dag() -> dict[str, DagNodeState]:
    return {
        "intake": DagNodeState(),
        "triage": DagNodeState(),
        "code_reader": DagNodeState(),
        "osv_audit": DagNodeState(),
        "patch_verifier": DagNodeState(),
        "policy_gate": DagNodeState(),
    }


def _reconstruct_snapshot(
    meta: dict[str, Any],
    events: list[dict[str, Any]],
    interrupt_payload: InterruptPayload | None = None,
    fallback_rate_limit: GitHubRateLimit | None = None,
) -> RunSnapshot:
    dag = _initial_dag()
    spans: list[dict[str, Any]] = []
    guardrails: list[dict[str, Any]] = []
    verifications: list[dict[str, Any]] = []
    advisories: list[dict[str, Any]] = []
    incident_brief: dict[str, Any] | None = None
    candidate_patch: dict[str, Any] | None = None
    policy_decision: dict[str, Any] | None = None
    postmortem_md: str | None = None
    active_model: str | None = None
    fallback_active = False
    error_obj: StructuredError | None = None
    rate_limit = fallback_rate_limit or GitHubRateLimit()
    last_seq = 0

    for ev in events:
        seq = int(ev["seq"])
        last_seq = max(last_seq, seq)
        etype = ev["event_type"]
        payload = ev["payload"] or {}
        if etype == "span":
            spans.append(payload)
            if payload.get("fallback_triggered"):
                fallback_active = True
        elif etype == "dag_node":
            nk = payload.get("node")
            if nk in dag:
                dag[nk] = DagNodeState(
                    status=payload.get("status", "idle"),
                    latency_ms=payload.get("latency_ms"),
                    detail=payload.get("detail"),
                )
        elif etype == "guardrail":
            guardrails.append(payload)
        elif etype == "incident_brief":
            incident_brief = payload
        elif etype == "osv_advisories":
            advisories = payload.get("advisories") or []
        elif etype == "candidate_patch":
            candidate_patch = payload
        elif etype == "verification_report":
            verifications.append(payload)
        elif etype == "policy_decision":
            policy_decision = payload
        elif etype == "postmortem":
            postmortem_md = payload.get("markdown")
        elif etype == "model_status":
            active_model = payload.get("active_model") or active_model
            fallback_active = bool(payload.get("fallback_active") or fallback_active)
        elif etype == "rate_limit":
            rate_limit = GitHubRateLimit.model_validate(payload)
        elif etype == "failed":
            error_obj = StructuredError(
                status_code=int(payload.get("status_code") or 500),
                code=str(payload.get("code") or "RUN_FAILED"),
                message=str(payload.get("message") or "Run failed"),
                detail=payload.get("detail"),
            )

    total_tokens = sum(int(s.get("tokens") or 0) for s in spans)
    elapsed_ms = max(
        (int(s.get("start_offset_ms") or 0) + int(s.get("duration_ms") or 0) for s in spans),
        default=0,
    )
    retry_count = max(0, len(verifications) - 1) if verifications else 0

    return RunSnapshot(
        thread_id=meta["thread_id"],
        repo_url=meta["repo_url"],
        status=meta["status"],
        chaos_config=ChaosConfig.model_validate(meta.get("chaos_config") or {}),
        dag_nodes=dag,
        retry_count=retry_count,
        active_model=active_model,
        fallback_active=fallback_active,
        total_tokens=total_tokens,
        elapsed_ms=elapsed_ms,
        github_rate_limit=rate_limit,
        spans=spans,
        incident_brief=incident_brief,
        osv_advisories=advisories,
        candidate_patch=candidate_patch,
        verification_history=verifications,
        policy_decision=policy_decision,
        postmortem_markdown=postmortem_md,
        guardrail_events=guardrails,
        interrupt_payload=interrupt_payload,
        error=error_obj,
        last_seq=last_seq,
    )


async def _extract_interrupt_payload(graph: Any, thread_id: str) -> InterruptPayload | None:
    try:
        snapshot = await graph.aget_state({"configurable": {"thread_id": thread_id}})
    except (PsycopgError, KeyError, RuntimeError, ValueError) as exc:
        logger.debug("Could not extract interrupt payload for %s: %s", thread_id, exc)
        return None
    if not snapshot or not getattr(snapshot, "tasks", None):
        return None
    cfg = getattr(snapshot, "config", {}) or {}
    checkpoint_id = (cfg.get("configurable") or {}).get("checkpoint_id")
    for task in snapshot.tasks:
        interrupts = getattr(task, "interrupts", None) or []
        if interrupts:
            val = interrupts[0].value if hasattr(interrupts[0], "value") else interrupts[0]
            if isinstance(val, dict):
                return InterruptPayload(
                    thread_id=val.get("thread_id", thread_id),
                    checkpoint_id=checkpoint_id,
                    trigger_reason=val.get("trigger_reason", "Human approval required."),
                    triggered_rules=val.get("triggered_rules") or [],
                    diff_preview=val.get("diff_preview") or "",
                    policy_decision=val.get("policy_decision"),
                )
    return None


def _parse_last_event_id(header_value: str | None) -> int:
    if not header_value:
        return 0
    cleaned = header_value.strip()
    return int(cleaned) if cleaned.isdigit() else 0


def create_app(
    *,
    settings: Settings | None = None,
    model_override: ModelOverrideFn | None = None,
    http_client: Any = None,
) -> FastAPI:
    install_secret_redacting_log_filter()
    cfg = settings or get_settings()
    cfg.export_runtime_env()
    rate_limiter = IpRateLimiter(
        max_requests=cfg.run_rate_limit_max,
        window_seconds=cfg.run_rate_limit_window_seconds,
    )
    mcp_rate_limiter = IpRateLimiter(
        max_requests=cfg.mcp_rate_limit_max,
        window_seconds=cfg.run_rate_limit_window_seconds,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with AsyncExitStack() as stack:
            pool = create_pool(cfg.database_url)
            await pool.open()
            stack.push_async_callback(pool.close)
            await init_app_schema(pool)

            checkpointer = AsyncPostgresSaver(pool)
            await checkpointer.setup()

            client = http_client or create_async_http_client(cfg.http_timeout_seconds)
            if http_client is None:
                stack.push_async_callback(client.aclose)

            timeout_tracker = ChaosTimeoutTracker()
            gh_client = GitHubClient(
                client,
                github_token=cfg.github_token,
                timeout_tracker=timeout_tracker,
            )
            osv_client = OsvClient(client, timeout_tracker=timeout_tracker)
            repo = TraceRepository(pool)

            deps = GraphRuntimeDeps(
                settings=cfg,
                repository=repo,
                github_client=gh_client,
                osv_client=osv_client,
                chaos_429_tracker=Chaos429Tracker(),
                chaos_timeout_tracker=timeout_tracker,
                model_override=model_override,
            )
            graph = compile_tracemedic_graph(deps, checkpointer)

            if cfg.github_token or http_client is None:
                asyncio.create_task(gh_client.fetch_rate_limit())

            app.state.settings = cfg
            app.state.pool = pool
            app.state.checkpointer = checkpointer
            app.state.repository = repo
            app.state.github_client = gh_client
            app.state.deps = deps
            app.state.graph = graph
            app.state.active_tasks = {}

            await stack.enter_async_context(mcp_http_app.lifespan(app))
            yield

            for task in list(app.state.active_tasks.values()):
                if not task.done():
                    task.cancel()

    app = FastAPI(
        title="TraceMedic API",
        version="1.0.0",
        description="Autonomous Incident Triage, Live Vulnerability Correlation & Guardrailed Remediation Swarm",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def security_guard_middleware(request: Request, call_next):
        # 1. Per-IP rate limit on direct /mcp Streamable HTTP endpoint.
        if request.url.path.startswith("/mcp"):
            retry_after = mcp_rate_limiter.check(_client_ip(request))
            if retry_after is not None:
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                    content={
                        "detail": {
                            "code": "MCP_RATE_LIMITED",
                            "message": f"MCP rate limit exceeded. Retry in {retry_after}s.",
                        }
                    },
                )

        # 2. Request body size cap (<= max_request_bytes) on POST requests.
        if request.method == "POST":
            cl = request.headers.get("content-length")
            if cl and cl.isdigit() and int(cl) > cfg.max_request_bytes:
                return JSONResponse(
                    status_code=413,
                    content={
                        "detail": {
                            "code": "PAYLOAD_TOO_LARGE",
                            "message": f"Request body exceeds {cfg.max_request_bytes} bytes limit.",
                        }
                    },
                )
            if not request.url.path.startswith("/mcp"):
                body = await request.body()
                if len(body) > cfg.max_request_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "detail": {
                                "code": "PAYLOAD_TOO_LARGE",
                                "message": f"Request body exceeds {cfg.max_request_bytes} bytes limit.",
                            }
                        },
                    )
        return await call_next(request)

    @app.exception_handler(Exception)
    async def safe_global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        safe_msg, _ = redact_secrets(str(exc))
        logger.error("Unhandled exception on %s %s: %s", request.method, request.url.path, safe_msg[:300])
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected internal error occurred.",
                }
            },
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Last-Event-ID"],
    )

    app.mount("/mcp", mcp_http_app)

    async def _run_graph_task(thread_id: str, input_payload: Any) -> None:
        repo: TraceRepository = app.state.repository
        graph = app.state.graph
        run_config = {"configurable": {"thread_id": thread_id}}
        try:
            await repo.update_run_status(thread_id, "running")
            await asyncio.wait_for(
                graph.ainvoke(input_payload, config=run_config),
                timeout=cfg.max_run_seconds,
            )

            intr = await _extract_interrupt_payload(graph, thread_id)
            if intr is not None:
                await repo.update_run_status(thread_id, "interrupted")
                await repo.append_run_event(
                    thread_id=thread_id,
                    event_type="interrupted",
                    payload=intr.model_dump(mode="json"),
                )
                return

            meta = await repo.get_run_metadata(thread_id)
            final_status = (meta or {}).get("status", "completed")
            if final_status == "running":
                final_status = "completed"
                await repo.update_run_status(thread_id, final_status)
            await repo.append_run_event(
                thread_id=thread_id,
                event_type=final_status if final_status in {"blocked", "completed"} else "completed",
                payload={"thread_id": thread_id, "status": final_status},
            )
        except TimeoutError:
            logger.warning(
                "Run %s failed (RUN_TIMEOUT): exceeded %ss wall-clock limit",
                thread_id,
                cfg.max_run_seconds,
            )
            await repo.update_run_status(thread_id, "failed")
            await repo.append_run_event(
                thread_id=thread_id,
                event_type="failed",
                payload={
                    "status_code": 504,
                    "code": "RUN_TIMEOUT",
                    "message": f"Run exceeded maximum wall-clock timeout ({cfg.max_run_seconds}s).",
                },
            )
        except asyncio.CancelledError:
            await repo.update_run_status(thread_id, "cancelled")
            await repo.append_run_event(
                thread_id=thread_id,
                event_type="cancelled",
                payload={"thread_id": thread_id, "status": "cancelled"},
            )
            raise
        except SSRFViolationError as exc:
            safe_msg, _ = redact_secrets(exc.message)
            await repo.update_run_status(thread_id, "failed")
            await repo.append_run_event(
                thread_id=thread_id,
                event_type="failed",
                payload={"status_code": 400, "code": exc.code, "message": safe_msg},
            )
        except GitHubApiError as exc:
            safe_msg, _ = redact_secrets(exc.message)
            logger.warning("Run %s failed (GITHUB_API_ERROR %s): %s", thread_id, exc.status_code, safe_msg[:300])
            await repo.update_run_status(thread_id, "failed")
            await repo.append_run_event(
                thread_id=thread_id,
                event_type="failed",
                payload={"status_code": exc.status_code, "code": "GITHUB_API_ERROR", "message": safe_msg},
            )
        except TokenBudgetExceededError as exc:
            safe_msg, _ = redact_secrets(str(exc))
            await repo.update_run_status(thread_id, "failed")
            await repo.append_run_event(
                thread_id=thread_id,
                event_type="failed",
                payload={"status_code": 429, "code": "TOKEN_BUDGET_EXCEEDED", "message": safe_msg},
            )
        except Exception as exc:  # noqa: BLE001 - task fault isolation boundary
            safe_msg, _ = redact_secrets(str(exc))
            logger.warning("Run %s failed (%s): %s", thread_id, type(exc).__name__, safe_msg[:300])
            await repo.update_run_status(thread_id, "failed")
            await repo.append_run_event(
                thread_id=thread_id,
                event_type="failed",
                payload={
                    "status_code": 500,
                    "code": type(exc).__name__,
                    "message": safe_msg[:400],
                },
            )
        finally:
            app.state.active_tasks.pop(thread_id, None)

    @app.get("/health/ready", response_model=HealthReadyResponse)
    async def health_ready() -> HealthReadyResponse:
        pg_ok = False
        try:
            async with app.state.pool.connection() as conn:
                await conn.execute("SELECT 1")
            pg_ok = True
        except (PsycopgError, OSError, TimeoutError) as exc:
            logger.warning("Readiness PostgreSQL probe failed: %s", redact_secrets(str(exc))[0])
            pg_ok = False

        chk_ok = app.state.checkpointer is not None and pg_ok
        llm_ok = bool(app.state.settings.resolved_google_api_key) or model_override is not None
        return HealthReadyResponse(
            status="ok" if (pg_ok and chk_ok) else "degraded",
            postgres="ok" if pg_ok else "error",
            checkpointer="ok" if chk_ok else "error",
            llm_configured=llm_ok,
            models={
                "fast": app.state.settings.tracemedic_fast_model,
                "reasoning": app.state.settings.tracemedic_reasoning_model,
                "fallback": app.state.settings.tracemedic_fallback_model,
            },
            github_rate_limit=app.state.github_client.last_rate_limit,
        )

    @app.get("/api/presets", response_model=list[PresetItem])
    async def get_presets() -> list[PresetItem]:
        return LIVE_PRESETS

    @app.get("/api/runs", response_model=list[RunSummaryItem])
    async def list_runs(limit: int = Query(default=10, ge=1, le=50)) -> list[RunSummaryItem]:
        rows = await app.state.repository.list_recent_runs(limit=limit)
        return [RunSummaryItem.model_validate(r) for r in rows]

    @app.post("/api/runs", response_model=RunCreateResponse, status_code=202)
    async def create_run(body: RunCreateRequest, request: Request) -> RunCreateResponse:
        retry_after = rate_limiter.check(_client_ip(request))
        if retry_after is not None:
            raise HTTPException(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                detail={
                    "code": "RATE_LIMITED",
                    "message": (
                        f"Rate limit exceeded ({cfg.run_rate_limit_max} runs per "
                        f"{cfg.run_rate_limit_window_seconds}s). Retry in {retry_after}s."
                    ),
                },
            )

        active_count = sum(1 for t in app.state.active_tasks.values() if not t.done())
        if active_count >= cfg.max_concurrent_runs:
            raise HTTPException(
                status_code=429,
                headers={"Retry-After": "10"},
                detail={
                    "code": "CONCURRENCY_LIMITED",
                    "message": (
                        f"Server at max concurrency ({cfg.max_concurrent_runs} active runs). "
                        "Retry in 10s."
                    ),
                },
            )

        try:
            target = validate_github_url(body.repo_url)
        except SSRFViolationError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": exc.code, "message": exc.message},
            ) from exc

        if not app.state.settings.resolved_google_api_key and model_override is None:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "LLM_NOT_CONFIGURED",
                    "message": (
                        "GOOGLE_API_KEY (or GEMINI_API_KEY) is not configured on the backend. "
                        "TraceMedic requires a live Gemini API key to execute triage runs."
                    ),
                },
            )

        thread_id = _generate_thread_id()
        chaos_dict = body.chaos_config.model_dump(mode="json")
        await app.state.repository.create_run(
            thread_id=thread_id,
            repo_url=target.canonical_url,
            status="queued",
            chaos_config=chaos_dict,
        )

        initial_state = {
            "thread_id": thread_id,
            "repo_url": target.canonical_url,
            "stack_trace": (body.stack_trace or "").strip(),
            "chaos_config": chaos_dict,
            "run_started_ms": int(time.time() * 1000),
            "retry_count": 0,
            "hitl_replan_count": 0,
            "total_tokens": 0,
            "trace_spans": [],
            "guardrail_events": [],
            "verification_history": [],
        }
        task = asyncio.create_task(_run_graph_task(thread_id, initial_state))
        app.state.active_tasks[thread_id] = task
        return RunCreateResponse(thread_id=thread_id, status="queued")

    @app.get("/api/runs/{thread_id}", response_model=RunSnapshot)
    async def get_run_snapshot(thread_id: str) -> RunSnapshot:
        _validate_thread_id(thread_id)
        meta = await app.state.repository.get_run_metadata(thread_id)
        if meta is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "RUN_NOT_FOUND", "message": "Thread not found."},
            )
        events = await app.state.repository.list_run_events(thread_id, after_seq=0)
        intr = await _extract_interrupt_payload(app.state.graph, thread_id)
        return _reconstruct_snapshot(
            meta,
            events,
            interrupt_payload=intr,
            fallback_rate_limit=app.state.github_client.last_rate_limit,
        )

    @app.get("/api/runs/{thread_id}/stream")
    async def stream_run_events(
        thread_id: str,
        request: Request,
        after_seq: int = Query(default=0, ge=0),
    ) -> StreamingResponse:
        _validate_thread_id(thread_id)
        meta = await app.state.repository.get_run_metadata(thread_id)
        if meta is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "RUN_NOT_FOUND", "message": "Thread not found."},
            )

        effective_after = max(after_seq, _parse_last_event_id(request.headers.get("last-event-id")))
        repo: TraceRepository = app.state.repository

        async def event_generator():
            queue = repo.broadcaster.subscribe(thread_id)
            sent_seq = effective_after
            try:
                history = await repo.list_run_events(thread_id, after_seq=effective_after)
                for ev in history:
                    sent_seq = max(sent_seq, int(ev["seq"]))
                    yield f"id: {ev['seq']}\nevent: {ev['event_type']}\ndata: {json.dumps(ev)}\n\n"
                    if ev["event_type"] in TERMINAL_EVENTS:
                        return

                latest_meta = await repo.get_run_metadata(thread_id)
                if latest_meta and latest_meta["status"] in TERMINAL_EVENTS:
                    return

                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(queue.get(), timeout=12.0)
                    except TimeoutError:
                        yield ": heartbeat\n\n"
                        continue
                    seq = int(ev["seq"])
                    if seq <= sent_seq:
                        continue
                    sent_seq = seq
                    yield f"id: {seq}\nevent: {ev['event_type']}\ndata: {json.dumps(ev)}\n\n"
                    if ev["event_type"] in TERMINAL_EVENTS:
                        break
            finally:
                repo.broadcaster.unsubscribe(thread_id, queue)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream; charset=utf-8",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/runs/{thread_id}/resume", response_model=RunCreateResponse)
    async def resume_run(thread_id: str, body: ResumeRequest) -> RunCreateResponse:
        _validate_thread_id(thread_id)
        meta = await app.state.repository.get_run_metadata(thread_id)
        if meta is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "RUN_NOT_FOUND", "message": "Thread not found."},
            )

        # Atomic PostgreSQL claim prevents concurrent double-resume corruption.
        claimed = await app.state.repository.claim_resume_slot(thread_id)
        if not claimed:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "RESUME_CONFLICT",
                    "message": "Thread is not interrupted or a resume is already in progress.",
                },
            )

        san = sanitize_untrusted_text(body.feedback or "")
        safe_feedback = san.cleaned_text.strip()

        await app.state.repository.append_run_event(
            thread_id=thread_id,
            event_type="hitl_resumed",
            payload={
                "approved": body.approved,
                "feedback": safe_feedback or None,
                "injection_quarantined": san.injection_detected,
            },
        )
        cmd = Command(resume={"approved": body.approved, "feedback": safe_feedback})
        task = asyncio.create_task(_run_graph_task(thread_id, cmd))
        app.state.active_tasks[thread_id] = task
        return RunCreateResponse(thread_id=thread_id, status="running")

    @app.post("/api/runs/{thread_id}/cancel")
    async def cancel_run(thread_id: str) -> dict[str, str]:
        _validate_thread_id(thread_id)
        task = app.state.active_tasks.get(thread_id)
        if task and not task.done():
            task.cancel()
        else:
            await app.state.repository.update_run_status(thread_id, "cancelled")
        return {"thread_id": thread_id, "status": "cancelled"}

    return app


app = create_app()
