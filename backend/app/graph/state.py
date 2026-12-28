from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class TraceMedicState(TypedDict, total=False):
    """Strict JSON-serializable state for LANGGRAPH_STRICT_MSGPACK + AsyncPostgresSaver."""

    thread_id: str
    repo_url: str
    stack_trace: str
    chaos_config: dict[str, bool]

    # Intake & repo context
    parsed_target: dict[str, Any]
    repo_meta: dict[str, Any]
    issue: dict[str, Any]
    repo_tree: list[str]
    recent_commits: list[dict[str, Any]]
    sanitized_text: str
    injection_detected: bool
    quarantined_snippets: list[dict[str, str]]
    github_rate_limit: dict[str, Any]

    # Triage + parallel fan-out outputs
    incident_brief: dict[str, Any]
    fetched_files: dict[str, str]
    osv_advisories: list[dict[str, Any]]
    osv_packages_checked: int
    osv_total_matches: int
    osv_degraded: bool
    osv_degraded_reason: str | None

    # Patch <-> Verifier cycle
    candidate_patch: dict[str, Any]
    verification_history: Annotated[list[dict[str, Any]], operator.add]
    retry_count: int
    last_verification_passed: bool
    last_verification_errors: list[str]

    # Policy gate + HITL interrupt
    policy_decision: dict[str, Any]
    hitl_decision: dict[str, Any] | None
    hitl_replan_count: int
    human_feedback: str | None

    # Final artifacts & telemetry
    postmortem_markdown: str
    status: str
    active_model: str
    fallback_active: bool
    total_tokens: Annotated[int, operator.add]
    run_started_ms: int
    trace_spans: Annotated[list[dict[str, Any]], operator.add]
    guardrail_events: Annotated[list[dict[str, Any]], operator.add]
