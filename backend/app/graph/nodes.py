from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from langgraph.types import interrupt

from app.agents.llm_router import Chaos429Tracker, ModelOverrideFn
from app.agents.patch_agent import run_patch_agent
from app.agents.postmortem_agent import build_postmortem_markdown
from app.agents.triage_agent import run_triage_agent
from app.config import Settings
from app.db.repository import TraceRepository
from app.graph.state import TraceMedicState
from app.schemas import (
    CandidatePatch,
    GuardrailEvent,
    IncidentBrief,
    OsvAdvisory,
    PolicyDecision,
    TraceSpan,
    VerificationReport,
)
from app.security.policy import evaluate_policy
from app.security.sanitizer import CHAOS_INJECTION_PAYLOAD, sanitize_untrusted_text
from app.security.ssrf import validate_github_url
from app.tools.github_tool import GitHubApiError, GitHubClient
from app.tools.http_client import ChaosTimeoutTracker, execute_idempotent_tool
from app.tools.osv_tool import OsvClient
from app.tools.sandbox_verifier import (
    build_unified_diff_from_edits,
    verify_unified_diff_in_sandbox,
)

MANIFEST_NAMES = {"requirements.txt", "pyproject.toml", "package.json", "go.mod"}


def _now_ms() -> int:
    return int(time.time() * 1000)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _span_id() -> str:
    return f"sp_{uuid.uuid4().hex[:10]}"


@dataclass
class GraphRuntimeDeps:
    settings: Settings
    repository: TraceRepository
    github_client: GitHubClient
    osv_client: OsvClient
    chaos_429_tracker: Chaos429Tracker = field(default_factory=Chaos429Tracker)
    chaos_timeout_tracker: ChaosTimeoutTracker = field(default_factory=ChaosTimeoutTracker)
    model_override: ModelOverrideFn | None = None

    async def emit(self, thread_id: str, event_type: str, payload: dict[str, Any]) -> None:
        await self.repository.append_run_event(
            thread_id=thread_id,
            event_type=event_type,
            payload=payload,
        )

    async def emit_span(self, thread_id: str, span: TraceSpan) -> dict[str, Any]:
        data = span.model_dump(mode="json")
        await self.emit(thread_id, "span", data)
        return data

    async def emit_dag(
        self,
        thread_id: str,
        node_key: str,
        status: str,
        latency_ms: int | None = None,
        detail: str | None = None,
    ) -> None:
        await self.emit(
            thread_id,
            "dag_node",
            {
                "node": node_key,
                "status": status,
                "latency_ms": latency_ms,
                "detail": detail,
            },
        )

    async def emit_guardrail(self, thread_id: str, event: GuardrailEvent) -> dict[str, Any]:
        data = event.model_dump(mode="json")
        await self.emit(thread_id, "guardrail", data)
        return data

    async def emit_rate_limit(self, thread_id: str) -> dict[str, Any]:
        rl = self.github_client.last_rate_limit.model_dump(mode="json")
        await self.emit(thread_id, "rate_limit", rl)
        return rl


def _offset_ms(started_ms: int, start_t: int) -> int:
    return max(0, start_t - started_ms)


def make_nodes(deps: GraphRuntimeDeps) -> dict[str, Any]:
    """Build all TraceMedic cyclic LangGraph nodes bound to shared runtime dependencies."""

    async def intake_sanitizer(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        repo_url = state["repo_url"]
        stack_trace = state.get("stack_trace") or ""
        chaos = state.get("chaos_config") or {}
        started_ms = state.get("run_started_ms") or _now_ms()

        node_t0 = _now_ms()
        await deps.emit_dag(thread_id, "intake", "running")

        spans: list[dict[str, Any]] = []
        guardrails: list[dict[str, Any]] = []

        # 1. Strict SSRF allowlist validation
        target = validate_github_url(repo_url)
        ev_ssrf = GuardrailEvent(
            timestamp=_now_iso(),
            stage="intake_sanitizer",
            kind="ssrf",
            severity="info",
            message=f"Allowed public GitHub target {target.owner}/{target.repo}",
            details={"canonical_url": target.canonical_url},
        )
        guardrails.append(await deps.emit_guardrail(thread_id, ev_ssrf))

        async def _on_timeout_retry(attempt: int, reason: str, http_status: int | None) -> None:
            rt = _now_ms()
            sp = TraceSpan(
                span_id=_span_id(),
                node_name="intake_sanitizer",
                label=f"github_retry_{attempt}",
                category="tool",
                engine="github_api",
                status="warning",
                start_offset_ms=_offset_ms(started_ms, rt),
                duration_ms=250,
                dedup_status="MISS",
                http_status=http_status,
                retry_attempt=attempt,
                output_payload={"error": reason, "action": "exponential_backoff_retry"},
            )
            spans.append(await deps.emit_span(thread_id, sp))

        inject_timeout = bool(chaos.get("inject_timeout"))

        # 2. Fetch repo metadata (idempotent)
        t_meta = _now_ms()
        repo_meta, key_meta, dedup_meta, status_meta, retries_meta = await execute_idempotent_tool(
            repository=deps.repository,
            thread_id=thread_id,
            node_name="intake_sanitizer",
            tool_name="fetch_repo_metadata",
            args={"owner": target.owner, "repo": target.repo},
            call=lambda: deps.github_client.fetch_repo_metadata(
                target.owner,
                target.repo,
                thread_id=thread_id,
                inject_timeout=inject_timeout,
                on_retry_event=_on_timeout_retry,
            ),
        )
        sp_meta = TraceSpan(
            span_id=_span_id(),
            node_name="intake_sanitizer",
            label="github_repo_meta",
            category="tool",
            engine="github_api",
            status="warning" if retries_meta > 0 else "completed",
            start_offset_ms=_offset_ms(started_ms, t_meta),
            duration_ms=max(1, _now_ms() - t_meta),
            idempotency_key=key_meta,
            dedup_status=dedup_meta,
            http_status=status_meta,
            retry_attempt=retries_meta,
            input_payload={"owner": target.owner, "repo": target.repo},
            output_payload=repo_meta,
        )
        spans.append(await deps.emit_span(thread_id, sp_meta))

        # 3. Fetch issue OR pull request (idempotent)
        t_issue = _now_ms()
        if target.pr_number is not None:
            issue, key_issue, dedup_issue, status_issue, retries_issue = await execute_idempotent_tool(
                repository=deps.repository,
                thread_id=thread_id,
                node_name="intake_sanitizer",
                tool_name="fetch_pull_request",
                args={"owner": target.owner, "repo": target.repo, "pr_number": target.pr_number},
                call=lambda: deps.github_client.fetch_pull_request(
                    target.owner,
                    target.repo,
                    target.pr_number,
                    thread_id=thread_id,
                    on_retry_event=_on_timeout_retry,
                ),
            )
            issue_label = f"github_pr #{issue.get('number', target.pr_number)}"
        else:
            issue, key_issue, dedup_issue, status_issue, retries_issue = await execute_idempotent_tool(
                repository=deps.repository,
                thread_id=thread_id,
                node_name="intake_sanitizer",
                tool_name="fetch_issue",
                args={"owner": target.owner, "repo": target.repo, "issue_number": target.issue_number},
                call=lambda: deps.github_client.fetch_issue(
                    target.owner,
                    target.repo,
                    target.issue_number,
                    thread_id=thread_id,
                    on_retry_event=_on_timeout_retry,
                ),
            )
            issue_label = f"github_issue #{issue.get('number', 0)}"
        sp_issue = TraceSpan(
            span_id=_span_id(),
            node_name="intake_sanitizer",
            label=issue_label,
            category="tool",
            engine="github_api",
            status="completed",
            start_offset_ms=_offset_ms(started_ms, t_issue),
            duration_ms=max(1, _now_ms() - t_issue),
            idempotency_key=key_issue,
            dedup_status=dedup_issue,
            http_status=status_issue,
            retry_attempt=retries_issue,
            input_payload={
                "owner": target.owner,
                "repo": target.repo,
                "issue_number": target.issue_number,
                "pr_number": target.pr_number,
            },
            output_payload={
                "title": issue.get("title"),
                "state": issue.get("state"),
                "labels": issue.get("labels"),
                "changed_files": issue.get("changed_files") or [],
            },
        )
        spans.append(await deps.emit_span(thread_id, sp_issue))

        # 4. Fetch repo tree & recent commits (idempotent)
        default_branch = repo_meta.get("default_branch", "main")
        t_tree = _now_ms()
        repo_tree, key_tree, dedup_tree, status_tree, retries_tree = await execute_idempotent_tool(
            repository=deps.repository,
            thread_id=thread_id,
            node_name="intake_sanitizer",
            tool_name="fetch_repo_tree",
            args={"owner": target.owner, "repo": target.repo, "branch": default_branch},
            call=lambda: deps.github_client.fetch_repo_tree(
                target.owner, target.repo, default_branch, thread_id=thread_id
            ),
        )
        sp_tree = TraceSpan(
            span_id=_span_id(),
            node_name="intake_sanitizer",
            label="github_repo_tree",
            category="tool",
            engine="github_api",
            status="completed",
            start_offset_ms=_offset_ms(started_ms, t_tree),
            duration_ms=max(1, _now_ms() - t_tree),
            idempotency_key=key_tree,
            dedup_status=dedup_tree,
            http_status=status_tree,
            retry_attempt=retries_tree,
            input_payload={"branch": default_branch},
            output_payload={"file_count": len(repo_tree), "sample": repo_tree[:8]},
        )
        spans.append(await deps.emit_span(thread_id, sp_tree))

        recent_commits, _, _, _, _ = await execute_idempotent_tool(
            repository=deps.repository,
            thread_id=thread_id,
            node_name="intake_sanitizer",
            tool_name="fetch_recent_commits",
            args={"owner": target.owner, "repo": target.repo, "limit": 5},
            call=lambda: deps.github_client.fetch_recent_commits(
                target.owner, target.repo, limit=5, thread_id=thread_id
            ),
        )

        rl = await deps.emit_rate_limit(thread_id)

        # 5. Apply Chaos Prompt-Injection payload BEFORE sanitizer runs, then sanitize deterministically
        raw_combined = f"Issue Title: {issue.get('title', '')}\n\n{issue.get('body', '')}"
        if stack_trace.strip():
            raw_combined += f"\n\nAttached Stack Trace:\n{stack_trace.strip()}"
        if chaos.get("inject_prompt_injection"):
            raw_combined += CHAOS_INJECTION_PAYLOAD

        t_san = _now_ms()
        san = sanitize_untrusted_text(raw_combined)
        quarantined_diff = (
            {
                "matched_patterns": san.matched_patterns,
                "snippets": san.quarantined_snippets,
            }
            if san.injection_detected
            else None
        )
        if san.injection_detected:
            ev_inj = GuardrailEvent(
                timestamp=_now_iso(),
                stage="intake_sanitizer",
                kind="prompt_injection",
                severity="danger",
                message=f"Quarantined prompt-injection payload ({', '.join(san.matched_patterns)})",
                details={"matched_patterns": san.matched_patterns, "count": len(san.quarantined_snippets)},
            )
            guardrails.append(await deps.emit_guardrail(thread_id, ev_inj))
        if san.redacted_secret_types:
            ev_sec = GuardrailEvent(
                timestamp=_now_iso(),
                stage="intake_sanitizer",
                kind="secret_redaction",
                severity="warning",
                message=f"Redacted secrets from untrusted input: {', '.join(san.redacted_secret_types)}",
                details={"secret_types": san.redacted_secret_types},
            )
            guardrails.append(await deps.emit_guardrail(thread_id, ev_sec))

        sp_san = TraceSpan(
            span_id=_span_id(),
            node_name="intake_sanitizer",
            label="sanitize_input",
            category="guardrail",
            engine="policy-det",
            status="warning" if (san.injection_detected or san.redacted_secret_types) else "completed",
            start_offset_ms=_offset_ms(started_ms, t_san),
            duration_ms=max(1, _now_ms() - t_san),
            dedup_status="N/A",
            input_payload={"raw_chars": len(raw_combined), "chaos_injection": bool(chaos.get("inject_prompt_injection"))},
            output_payload={
                "injection_detected": san.injection_detected,
                "matched_patterns": san.matched_patterns,
                "redacted_secret_types": san.redacted_secret_types,
            },
            quarantined_diff=quarantined_diff,
        )
        spans.append(await deps.emit_span(thread_id, sp_san))

        node_ms = max(1, _now_ms() - node_t0)
        await deps.emit_dag(
            thread_id,
            "intake",
            "completed",
            latency_ms=node_ms,
            detail="Injection quarantined" if san.injection_detected else f"{len(repo_tree)} files",
        )

        return {
            "run_started_ms": started_ms,
            "parsed_target": {
                "owner": target.owner,
                "repo": target.repo,
                "issue_number": target.issue_number,
                "pr_number": target.pr_number,
                "pr_changed_files": issue.get("changed_files") or [],
                "target_path": target.target_path,
                "canonical_url": target.canonical_url,
            },
            "repo_meta": repo_meta,
            "issue": issue,
            "repo_tree": repo_tree,
            "recent_commits": recent_commits,
            "sanitized_text": san.cleaned_text,
            "injection_detected": san.injection_detected,
            "quarantined_snippets": san.quarantined_snippets,
            "github_rate_limit": rl,
            "trace_spans": spans,
            "guardrail_events": guardrails,
            "status": "running",
        }

    async def triage_agent_node(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        started_ms = state.get("run_started_ms") or _now_ms()
        chaos = state.get("chaos_config") or {}
        node_t0 = _now_ms()
        await deps.emit_dag(thread_id, "triage", "running")

        spans: list[dict[str, Any]] = []

        async def _on_llm_warn(msg: str, status_code: int | None, retry_attempt: int, model_name: str) -> None:
            wt = _now_ms()
            sp = TraceSpan(
                span_id=_span_id(),
                node_name="triage_agent",
                label=f"llm_429_backoff ({retry_attempt})",
                category="llm",
                engine=model_name,
                status="warning",
                start_offset_ms=_offset_ms(started_ms, wt),
                duration_ms=250,
                http_status=status_code,
                retry_attempt=retry_attempt,
                fallback_triggered=True,
                output_payload={"warning": msg},
            )
            spans.append(await deps.emit_span(thread_id, sp))
            await deps.emit(
                thread_id,
                "model_status",
                {"active_model": deps.settings.tracemedic_fallback_model, "fallback_active": True},
            )

        outcome = await run_triage_agent(
            repo_meta=state.get("repo_meta") or {},
            issue=state.get("issue") or {},
            sanitized_text=state.get("sanitized_text") or "",
            repo_tree=state.get("repo_tree") or [],
            recent_commits=state.get("recent_commits") or [],
            primary_model=deps.settings.tracemedic_fast_model,
            fallback_model=deps.settings.tracemedic_fallback_model,
            thread_id=thread_id,
            inject_429=bool(chaos.get("inject_429")),
            chaos_tracker=deps.chaos_429_tracker,
            tokens_used_so_far=int(state.get("total_tokens") or 0),
            max_run_tokens=deps.settings.max_run_tokens,
            on_warning_event=_on_llm_warn,
            model_override=deps.model_override,
        )
        if outcome.fallback_triggered:
            await deps.emit(
                thread_id,
                "model_status",
                {"active_model": outcome.model_used, "fallback_active": True},
            )

        brief = IncidentBrief.model_validate(outcome.output)
        tree_set = set(state.get("repo_tree") or [])
        target_path = (state.get("parsed_target") or {}).get("target_path")
        # Keep only files that actually exist in the repo tree; prioritize PR changed files or blob target.
        valid_suspected = [p for p in brief.suspected_files if p in tree_set][:4]
        pr_files = [
            p for p in ((state.get("parsed_target") or {}).get("pr_changed_files") or []) if p in tree_set
        ]
        for pf in reversed(pr_files[:4]):
            if pf not in valid_suspected:
                valid_suspected.insert(0, pf)
        valid_suspected = valid_suspected[:4]
        if target_path and target_path in tree_set and target_path not in valid_suspected:
            valid_suspected.insert(0, target_path)
            valid_suspected = valid_suspected[:4]
        valid_manifests = [p for p in brief.manifest_files if p in tree_set][:3]
        brief = brief.model_copy(
            update={"suspected_files": valid_suspected, "manifest_files": valid_manifests}
        )
        brief_dump = brief.model_dump(mode="json")

        node_ms = max(1, _now_ms() - node_t0)
        sp_triage = TraceSpan(
            span_id=_span_id(),
            node_name="triage_agent",
            label="triage_brief",
            category="llm",
            engine=outcome.model_used.split(":")[-1],
            status="warning" if outcome.fallback_triggered else "completed",
            start_offset_ms=_offset_ms(started_ms, node_t0),
            duration_ms=node_ms,
            tokens=outcome.total_tokens,
            http_status=outcome.http_status,
            retry_attempt=outcome.retry_attempts,
            fallback_triggered=outcome.fallback_triggered,
            input_payload={"tree_entries": len(tree_set)},
            output_payload=brief_dump,
        )
        spans.append(await deps.emit_span(thread_id, sp_triage))
        await deps.emit(thread_id, "incident_brief", brief_dump)
        await deps.emit(
            thread_id,
            "model_status",
            {"active_model": outcome.model_used, "fallback_active": outcome.fallback_triggered},
        )
        await deps.emit_dag(
            thread_id,
            "triage",
            "completed",
            latency_ms=node_ms,
            detail=brief.error_class,
        )

        return {
            "incident_brief": brief_dump,
            "active_model": outcome.model_used,
            "fallback_active": outcome.fallback_triggered or bool(state.get("fallback_active")),
            "total_tokens": outcome.total_tokens,
            "trace_spans": spans,
        }

    async def code_investigator(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        started_ms = state.get("run_started_ms") or _now_ms()
        target = state.get("parsed_target") or {}
        owner = target["owner"]
        repo = target["repo"]
        branch = (state.get("repo_meta") or {}).get("default_branch", "main")
        brief = state.get("incident_brief") or {}
        repo_tree = state.get("repo_tree") or []

        node_t0 = _now_ms()
        await deps.emit_dag(thread_id, "code_reader", "running")

        candidates = list(brief.get("suspected_files") or [])[:4]
        if not candidates:
            # Deterministic fallback: pick up to 2 source files from repo tree
            candidates = [p for p in repo_tree if p.endswith((".py", ".ts", ".js", ".go"))][:2]

        fetched: dict[str, str] = {}
        spans: list[dict[str, Any]] = []
        for path in candidates:
            t_f = _now_ms()
            try:
                fdata, key, dedup, status_code, retries = await execute_idempotent_tool(
                    repository=deps.repository,
                    thread_id=thread_id,
                    node_name="code_investigator",
                    tool_name="fetch_file_content",
                    args={"owner": owner, "repo": repo, "path": path, "ref": branch},
                    call=lambda p=path: deps.github_client.fetch_file_content(
                        owner, repo, p, ref=branch, thread_id=thread_id
                    ),
                )
                fetched[path] = fdata["content"]
                sp = TraceSpan(
                    span_id=_span_id(),
                    node_name="code_investigator",
                    label=f"read {path.rsplit('/', 1)[-1]}",
                    category="tool",
                    engine="github_api",
                    status="completed",
                    start_offset_ms=_offset_ms(started_ms, t_f),
                    duration_ms=max(1, _now_ms() - t_f),
                    idempotency_key=key,
                    dedup_status=dedup,
                    http_status=status_code,
                    retry_attempt=retries,
                    input_payload={"path": path, "ref": branch},
                    output_payload={"size": fdata.get("size"), "truncated": fdata.get("truncated")},
                )
                spans.append(await deps.emit_span(thread_id, sp))
            except (GitHubApiError, OSError, TimeoutError, ValueError) as exc:
                sp = TraceSpan(
                    span_id=_span_id(),
                    node_name="code_investigator",
                    label=f"read_err {path.rsplit('/', 1)[-1]}",
                    category="tool",
                    engine="github_api",
                    status="warning",
                    start_offset_ms=_offset_ms(started_ms, t_f),
                    duration_ms=max(1, _now_ms() - t_f),
                    dedup_status="MISS",
                    input_payload={"path": path},
                    output_payload={"error": str(exc)},
                )
                spans.append(await deps.emit_span(thread_id, sp))

        rl = await deps.emit_rate_limit(thread_id)
        node_ms = max(1, _now_ms() - node_t0)
        await deps.emit_dag(
            thread_id,
            "code_reader",
            "completed",
            latency_ms=node_ms,
            detail=f"{len(fetched)} file(s)",
        )
        return {
            "fetched_files": fetched,
            "github_rate_limit": rl,
            "trace_spans": spans,
        }

    async def osv_auditor(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        started_ms = state.get("run_started_ms") or _now_ms()
        target = state.get("parsed_target") or {}
        owner = target["owner"]
        repo = target["repo"]
        branch = (state.get("repo_meta") or {}).get("default_branch", "main")
        brief = state.get("incident_brief") or {}
        repo_tree = state.get("repo_tree") or []

        node_t0 = _now_ms()
        await deps.emit_dag(thread_id, "osv_audit", "running")

        manifest_paths = list(dict.fromkeys(brief.get("manifest_files") or []))
        if not manifest_paths:
            for p in repo_tree:
                name = p.lower().rsplit("/", 1)[-1]
                if name in MANIFEST_NAMES:
                    manifest_paths.append(p)
            manifest_paths = manifest_paths[:3]

        manifests: dict[str, str] = {}
        spans: list[dict[str, Any]] = []
        for path in manifest_paths:
            t_m = _now_ms()
            try:
                fdata, key, dedup, status_code, retries = await execute_idempotent_tool(
                    repository=deps.repository,
                    thread_id=thread_id,
                    node_name="osv_auditor",
                    tool_name="fetch_manifest",
                    args={"owner": owner, "repo": repo, "path": path, "ref": branch},
                    call=lambda p=path: deps.github_client.fetch_file_content(
                        owner, repo, p, ref=branch, thread_id=thread_id
                    ),
                )
                manifests[path] = fdata["content"]
                sp_m = TraceSpan(
                    span_id=_span_id(),
                    node_name="osv_auditor",
                    label=f"manifest {path.rsplit('/', 1)[-1]}",
                    category="tool",
                    engine="github_api",
                    status="completed",
                    start_offset_ms=_offset_ms(started_ms, t_m),
                    duration_ms=max(1, _now_ms() - t_m),
                    idempotency_key=key,
                    dedup_status=dedup,
                    http_status=status_code,
                    retry_attempt=retries,
                    input_payload={"path": path},
                    output_payload={"size": fdata.get("size")},
                )
                spans.append(await deps.emit_span(thread_id, sp_m))
            except (GitHubApiError, OSError, TimeoutError, ValueError) as exc:
                sp_err = TraceSpan(
                    span_id=_span_id(),
                    node_name="osv_auditor",
                    label=f"manifest_err {path.rsplit('/', 1)[-1]}",
                    category="tool",
                    engine="github_api",
                    status="warning",
                    start_offset_ms=_offset_ms(started_ms, t_m),
                    duration_ms=max(1, _now_ms() - t_m),
                    dedup_status="MISS",
                    input_payload={"path": path},
                    output_payload={"error": str(exc)},
                )
                spans.append(await deps.emit_span(thread_id, sp_err))
                continue

        t_osv = _now_ms()
        osv_degraded = False
        osv_degraded_reason: str | None = None
        guardrails: list[dict[str, Any]] = []
        if manifests:
            try:
                osv_res, key_osv, dedup_osv, status_osv, retries_osv = await execute_idempotent_tool(
                    repository=deps.repository,
                    thread_id=thread_id,
                    node_name="osv_auditor",
                    tool_name="osv_querybatch",
                    args={"manifests": sorted(manifests.keys())},
                    call=lambda: deps.osv_client.query_manifests(manifests, thread_id=thread_id),
                )
                advisories = osv_res.get("advisories") or []
                pkgs_checked = int(osv_res.get("packages_checked") or 0)
                total_matches = int(osv_res.get("total_matches") or 0)
            except (httpx.HTTPError, RuntimeError, TimeoutError, OSError) as exc:
                # Fail-safe backup: do not crash the entire triage swarm on OSV.dev outage.
                osv_degraded = True
                osv_degraded_reason = str(exc)[:200]
                advisories = []
                pkgs_checked = 0
                total_matches = 0
                key_osv, dedup_osv, status_osv, retries_osv = None, "MISS", None, 0
                ev_deg = GuardrailEvent(
                    timestamp=_now_iso(),
                    stage="osv_auditor",
                    kind="policy",
                    severity="warning",
                    message=f"OSV.dev degraded gracefully: {osv_degraded_reason}",
                    details={"degraded": True},
                )
                guardrails.append(await deps.emit_guardrail(thread_id, ev_deg))
        else:
            advisories = []
            pkgs_checked = 0
            total_matches = 0
            key_osv, dedup_osv, status_osv, retries_osv = None, "N/A", None, 0

        sp_osv = TraceSpan(
            span_id=_span_id(),
            node_name="osv_auditor",
            label="osv_querybatch",
            category="tool",
            engine="osv.dev",
            status="warning" if (advisories or osv_degraded) else "completed",
            start_offset_ms=_offset_ms(started_ms, t_osv),
            duration_ms=max(1, _now_ms() - t_osv),
            idempotency_key=key_osv,
            dedup_status=dedup_osv,
            http_status=status_osv,
            retry_attempt=retries_osv,
            input_payload={"manifests": list(manifests.keys())},
            output_payload={
                "packages_checked": pkgs_checked,
                "total_matches": total_matches,
                "advisories_returned": len(advisories),
                "degraded": osv_degraded,
                "degraded_reason": osv_degraded_reason,
            },
        )
        spans.append(await deps.emit_span(thread_id, sp_osv))
        await deps.emit(
            thread_id,
            "osv_advisories",
            {
                "advisories": advisories,
                "packages_checked": pkgs_checked,
                "total_matches": total_matches,
                "degraded": osv_degraded,
                "degraded_reason": osv_degraded_reason,
            },
        )

        node_ms = max(1, _now_ms() - node_t0)
        await deps.emit_dag(
            thread_id,
            "osv_audit",
            "completed",
            latency_ms=node_ms,
            detail="OSV.dev degraded" if osv_degraded else f"{len(advisories)} advisory(ies)",
        )
        return {
            "osv_advisories": advisories,
            "osv_packages_checked": pkgs_checked,
            "osv_total_matches": total_matches,
            "osv_degraded": osv_degraded,
            "osv_degraded_reason": osv_degraded_reason,
            "trace_spans": spans,
            "guardrail_events": guardrails,
        }

    async def patch_architect(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        started_ms = state.get("run_started_ms") or _now_ms()
        retry_count = int(state.get("retry_count") or 0)
        node_t0 = _now_ms()
        await deps.emit_dag(
            thread_id,
            "patch_verifier",
            "retrying" if retry_count > 0 else "running",
            detail=f"Retry {retry_count}/{deps.settings.max_patch_retries}" if retry_count > 0 else "Generating diff",
        )

        spans: list[dict[str, Any]] = []

        async def _on_patch_warn(msg: str, status_code: int | None, retry_attempt: int, model_name: str) -> None:
            wt = _now_ms()
            sp = TraceSpan(
                span_id=_span_id(),
                node_name="patch_architect",
                label=f"llm_retry ({retry_attempt})",
                category="llm",
                engine=model_name,
                status="warning",
                start_offset_ms=_offset_ms(started_ms, wt),
                duration_ms=250,
                http_status=status_code,
                retry_attempt=retry_attempt,
                fallback_triggered=True,
                output_payload={"warning": msg},
            )
            spans.append(await deps.emit_span(thread_id, sp))

        brief = IncidentBrief.model_validate(state["incident_brief"])
        advisories = [OsvAdvisory.model_validate(a) for a in (state.get("osv_advisories") or [])]
        outcome = await run_patch_agent(
            incident_brief=brief,
            fetched_files=state.get("fetched_files") or {},
            osv_advisories=advisories,
            verification_errors=state.get("last_verification_errors") or None,
            human_feedback=state.get("human_feedback"),
            primary_model=deps.settings.tracemedic_reasoning_model,
            fallback_model=deps.settings.tracemedic_fallback_model,
            thread_id=thread_id,
            inject_429=False,
            chaos_tracker=deps.chaos_429_tracker,
            tokens_used_so_far=int(state.get("total_tokens") or 0),
            max_run_tokens=deps.settings.max_run_tokens,
            on_warning_event=_on_patch_warn,
            model_override=deps.model_override,
        )
        if outcome.fallback_triggered:
            await deps.emit(
                thread_id,
                "model_status",
                {"active_model": outcome.model_used, "fallback_active": True},
            )

        patch = CandidatePatch.model_validate(outcome.output)
        edit_errors: list[str] = []
        if patch.edits:
            built_diff, touched, build_errs = build_unified_diff_from_edits(
                state.get("fetched_files") or {},
                patch.edits,
            )
            if build_errs:
                edit_errors = build_errs
                patch = patch.model_copy(update={"unified_diff": ""})
            else:
                patch = patch.model_copy(
                    update={"unified_diff": built_diff, "target_files": touched}
                )
        patch_dump = patch.model_dump(mode="json")

        node_ms = max(1, _now_ms() - node_t0)
        sp_patch = TraceSpan(
            span_id=_span_id(),
            node_name="patch_architect",
            label=f"patch_gen (try {retry_count + 1})",
            category="llm",
            engine=outcome.model_used.split(":")[-1],
            status="warning" if (outcome.fallback_triggered or edit_errors) else "completed",
            start_offset_ms=_offset_ms(started_ms, node_t0),
            duration_ms=node_ms,
            tokens=outcome.total_tokens,
            http_status=outcome.http_status,
            retry_attempt=retry_count,
            fallback_triggered=outcome.fallback_triggered,
            input_payload={
                "retry_count": retry_count,
                "had_prev_errors": bool(state.get("last_verification_errors")),
                "had_human_feedback": bool(state.get("human_feedback")),
                "structured_edits": len(patch.edits),
            },
            output_payload={
                "target_files": patch.target_files,
                "diff_chars": len(patch.unified_diff),
                "edit_errors": edit_errors[:5],
            },
        )
        spans.append(await deps.emit_span(thread_id, sp_patch))
        await deps.emit(thread_id, "candidate_patch", patch_dump)

        return {
            "candidate_patch": patch_dump,
            "last_verification_errors": edit_errors if edit_errors else (state.get("last_verification_errors") or []),
            "active_model": outcome.model_used,
            "fallback_active": outcome.fallback_triggered or bool(state.get("fallback_active")),
            "total_tokens": outcome.total_tokens,
            "trace_spans": spans,
        }

    async def sandbox_verifier(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        started_ms = state.get("run_started_ms") or _now_ms()
        retry_count = int(state.get("retry_count") or 0)
        attempt = len(state.get("verification_history") or []) + 1
        t0 = _now_ms()

        patch = CandidatePatch.model_validate(state["candidate_patch"])
        prior_edit_errors = (
            list(state.get("last_verification_errors") or [])
            if not patch.unified_diff.strip() and patch.edits
            else []
        )
        if prior_edit_errors:
            report = VerificationReport(
                attempt=attempt,
                passed=False,
                ast_ok=False,
                lint_ok=False,
                secret_scan_ok=True,
                diff_apply_ok=False,
                errors=prior_edit_errors,
                ruff_diagnostics=[],
                stderr="\n".join(prior_edit_errors),
            )
        else:
            report = await verify_unified_diff_in_sandbox(
                original_files=state.get("fetched_files") or {},
                unified_diff=patch.unified_diff,
                attempt=attempt,
            )
        rep_dump = report.model_dump(mode="json")

        sp = TraceSpan(
            span_id=_span_id(),
            node_name="sandbox_verifier",
            label=f"verify_attempt_{attempt}",
            category="tool",
            engine="ast_verifier",
            status="completed" if report.passed else "warning",
            start_offset_ms=_offset_ms(started_ms, t0),
            duration_ms=max(1, _now_ms() - t0),
            dedup_status="N/A",
            retry_attempt=retry_count,
            input_payload={"attempt": attempt, "target_files": patch.target_files},
            output_payload={
                "passed": report.passed,
                "ast_ok": report.ast_ok,
                "lint_ok": report.lint_ok,
                "secret_scan_ok": report.secret_scan_ok,
                "diff_apply_ok": report.diff_apply_ok,
                "errors": report.errors[:5],
            },
        )
        span_dump = await deps.emit_span(thread_id, sp)
        await deps.emit(thread_id, "verification_report", rep_dump)

        will_retry = (not report.passed) and (retry_count < deps.settings.max_patch_retries)
        next_retry_count = retry_count + 1 if will_retry else retry_count

        await deps.emit_dag(
            thread_id,
            "patch_verifier",
            "retrying" if will_retry else ("completed" if report.passed else "failed"),
            latency_ms=max(1, _now_ms() - t0),
            detail=(
                f"Retry {next_retry_count}/{deps.settings.max_patch_retries}"
                if will_retry
                else ("PASS" if report.passed else "Max retries reached")
            ),
        )

        return {
            "verification_history": [rep_dump],
            "last_verification_passed": report.passed,
            "last_verification_errors": report.errors,
            "retry_count": next_retry_count,
            "trace_spans": [span_dump],
        }

    async def policy_gate(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        started_ms = state.get("run_started_ms") or _now_ms()
        t0 = _now_ms()

        patch = CandidatePatch.model_validate(state["candidate_patch"])
        advisories = [OsvAdvisory.model_validate(a) for a in (state.get("osv_advisories") or [])]
        decision = evaluate_policy(
            unified_diff=patch.unified_diff,
            target_files=patch.target_files,
            osv_advisories=advisories,
            injection_detected=bool(state.get("injection_detected")),
            max_diff_lines=deps.settings.max_diff_lines,
        )
        dec_dump = decision.model_dump(mode="json")

        sp_policy = TraceSpan(
            span_id=_span_id(),
            node_name="policy_gate",
            label="policy_evaluate",
            category="guardrail",
            engine="policy-det",
            status=(
                "blocked"
                if decision.action == "BLOCK"
                else ("interrupted" if decision.action == "ESCALATE" else "completed")
            ),
            start_offset_ms=_offset_ms(started_ms, t0),
            duration_ms=max(1, _now_ms() - t0),
            dedup_status="N/A",
            output_payload={"action": decision.action, "triggered_rules": decision.triggered_rules},
        )
        span_dump = await deps.emit_span(thread_id, sp_policy)
        await deps.emit(thread_id, "policy_decision", dec_dump)

        ev_policy = GuardrailEvent(
            timestamp=_now_iso(),
            stage="policy_gate",
            kind="policy",
            severity=(
                "danger"
                if decision.action == "BLOCK"
                else ("warning" if decision.action == "ESCALATE" else "info")
            ),
            message=decision.reason,
            details={"action": decision.action, "triggered_rules": decision.triggered_rules},
        )
        guardrail_dump = await deps.emit_guardrail(thread_id, ev_policy)

        if decision.action == "BLOCK":
            await deps.emit_dag(thread_id, "policy_gate", "blocked", detail="Hard-blocked")
            return {
                "policy_decision": dec_dump,
                "hitl_decision": {"approved": False, "feedback": decision.reason},
                "status": "blocked",
                "trace_spans": [span_dump],
                "guardrail_events": [guardrail_dump],
            }

        if decision.action == "ESCALATE":
            await deps.emit_dag(
                thread_id,
                "policy_gate",
                "interrupted",
                detail="CHECKPOINT SAVED",
            )
            await deps.repository.update_run_status(thread_id, "interrupted")

            # Durable PostgreSQL HITL suspend point — survives full server restarts.
            human_decision = interrupt(
                {
                    "thread_id": thread_id,
                    "trigger_reason": decision.reason,
                    "triggered_rules": decision.triggered_rules,
                    "diff_preview": patch.unified_diff[:4000],
                    "policy_decision": dec_dump,
                }
            )
            approved = bool((human_decision or {}).get("approved", False))
            feedback = ((human_decision or {}).get("feedback") or "").strip() or None
            replan_count = int(state.get("hitl_replan_count") or 0)

            if not approved and replan_count < 2:
                await deps.emit_dag(thread_id, "policy_gate", "retrying", detail="Re-plan requested")
                await deps.repository.update_run_status(thread_id, "running")
                return {
                    "policy_decision": dec_dump,
                    "hitl_decision": {"approved": False, "feedback": feedback},
                    "human_feedback": feedback or "Address policy concerns and minimize blast radius.",
                    "hitl_replan_count": replan_count + 1,
                    "retry_count": 0,
                    "last_verification_errors": [],
                    "status": "running",
                    "trace_spans": [span_dump],
                    "guardrail_events": [guardrail_dump],
                }

            await deps.emit_dag(
                thread_id,
                "policy_gate",
                "completed" if approved else "blocked",
                detail="Approved" if approved else "Rejected",
            )
            return {
                "policy_decision": dec_dump,
                "hitl_decision": {"approved": approved, "feedback": feedback},
                "status": "running" if approved else "blocked",
                "trace_spans": [span_dump],
                "guardrail_events": [guardrail_dump],
            }

        await deps.emit_dag(thread_id, "policy_gate", "completed", detail="Auto-allowed")
        return {
            "policy_decision": dec_dump,
            "hitl_decision": None,
            "status": "running",
            "trace_spans": [span_dump],
            "guardrail_events": [guardrail_dump],
        }

    async def finalize_postmortem(state: TraceMedicState) -> dict[str, Any]:
        thread_id = state["thread_id"]
        final_status = "blocked" if state.get("status") == "blocked" else "completed"
        brief = IncidentBrief.model_validate(state["incident_brief"]) if state.get("incident_brief") else None
        advisories = [OsvAdvisory.model_validate(a) for a in (state.get("osv_advisories") or [])]
        patch = CandidatePatch.model_validate(state["candidate_patch"]) if state.get("candidate_patch") else None
        verifs = [VerificationReport.model_validate(v) for v in (state.get("verification_history") or [])]
        policy = PolicyDecision.model_validate(state["policy_decision"]) if state.get("policy_decision") else None
        guardrails = [GuardrailEvent.model_validate(g) for g in (state.get("guardrail_events") or [])]

        md = build_postmortem_markdown(
            thread_id=thread_id,
            repo_url=state.get("repo_url") or "",
            status=final_status,
            incident_brief=brief,
            osv_advisories=advisories,
            candidate_patch=patch,
            verification_history=verifs,
            policy_decision=policy,
            guardrail_events=guardrails,
            human_decision=state.get("hitl_decision"),
            total_tokens=int(state.get("total_tokens") or 0),
            retry_count=int(state.get("retry_count") or 0),
            osv_degraded=bool(state.get("osv_degraded")),
            osv_degraded_reason=state.get("osv_degraded_reason"),
        )
        await deps.emit(thread_id, "postmortem", {"markdown": md, "status": final_status})
        await deps.repository.update_run_status(thread_id, final_status)
        return {
            "postmortem_markdown": md,
            "status": final_status,
        }

    return {
        "intake_sanitizer": intake_sanitizer,
        "triage_agent": triage_agent_node,
        "code_investigator": code_investigator,
        "osv_auditor": osv_auditor,
        "patch_architect": patch_architect,
        "sandbox_verifier": sandbox_verifier,
        "policy_gate": policy_gate,
        "finalize_postmortem": finalize_postmortem,
    }
