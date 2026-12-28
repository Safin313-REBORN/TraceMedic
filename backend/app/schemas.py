from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

RunStatus = Literal["queued", "running", "interrupted", "completed", "blocked", "failed", "cancelled"]
DagNodeStatus = Literal["idle", "running", "retrying", "interrupted", "completed", "blocked", "failed"]
SpanCategory = Literal["node", "tool", "llm", "guardrail"]
SpanStatus = Literal["running", "completed", "warning", "failed", "blocked", "interrupted"]
DedupStatus = Literal["MISS", "HIT", "N/A"]
PolicyAction = Literal["ALLOW", "ESCALATE", "BLOCK"]
PolicyRuleStatus = Literal["PASS", "ESCALATE", "BLOCK"]


class ChaosConfig(BaseModel):
    inject_429: bool = False
    inject_timeout: bool = False
    inject_prompt_injection: bool = False


class RunCreateRequest(BaseModel):
    repo_url: str = Field(..., min_length=1, max_length=500)
    stack_trace: str | None = Field(default=None, max_length=12000)
    chaos_config: ChaosConfig = Field(default_factory=ChaosConfig)


class RunCreateResponse(BaseModel):
    thread_id: str
    status: Literal["queued", "running"]


class ResumeRequest(BaseModel):
    approved: bool
    feedback: str | None = Field(default=None, max_length=1000)


class PresetItem(BaseModel):
    id: str
    label: str
    scenario: str
    repo_url: str
    description: str
    highlights: list[str]


class GitHubRateLimit(BaseModel):
    remaining: int | None = None
    limit: int | None = None
    reset_at: int | None = None


class HealthReadyResponse(BaseModel):
    status: Literal["ok", "degraded"]
    postgres: Literal["ok", "error"]
    checkpointer: Literal["ok", "error"]
    llm_configured: bool
    models: dict[str, str]
    github_rate_limit: GitHubRateLimit


class SanitizationResult(BaseModel):
    cleaned_text: str
    injection_detected: bool
    matched_patterns: list[str] = Field(default_factory=list)
    quarantined_snippets: list[dict[str, str]] = Field(default_factory=list)
    redacted_secret_types: list[str] = Field(default_factory=list)


class CitedSourceLine(BaseModel):
    path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    github_url: str
    reason: str

    @field_validator("github_url")
    @classmethod
    def validate_github_url_scheme(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("https://github.com/"):
            raise ValueError("github_url must start with https://github.com/")
        return cleaned


class IncidentBrief(BaseModel):
    error_class: str
    root_cause: str
    confidence: float = Field(ge=0.0, le=1.0)
    suspected_files: list[str] = Field(default_factory=list)
    manifest_files: list[str] = Field(default_factory=list)
    cited_lines: list[CitedSourceLine] = Field(default_factory=list)


class OsvAdvisory(BaseModel):
    id: str
    summary: str
    package: str
    ecosystem: str
    installed_version: str
    fixed_version: str | None = None
    severity: str = "UNKNOWN"
    osv_url: str

    @field_validator("osv_url")
    @classmethod
    def validate_osv_url_scheme(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("https://osv.dev/"):
            raise ValueError("osv_url must start with https://osv.dev/")
        return cleaned


class FileEdit(BaseModel):
    file_path: str = Field(..., min_length=1, max_length=300)
    original_snippet: str = Field(..., min_length=1)
    replacement_snippet: str


class CandidatePatch(BaseModel):
    target_files: list[str] = Field(default_factory=list)
    edits: list[FileEdit] = Field(default_factory=list)
    unified_diff: str = ""
    rationale: str
    rollback_steps: list[str] = Field(default_factory=list)


class RunSummaryItem(BaseModel):
    thread_id: str
    repo_url: str
    status: RunStatus
    created_at: str | None = None


class VerificationReport(BaseModel):
    attempt: int
    passed: bool
    ast_ok: bool
    lint_ok: bool
    secret_scan_ok: bool
    diff_apply_ok: bool
    errors: list[str] = Field(default_factory=list)
    ruff_diagnostics: list[dict[str, Any]] = Field(default_factory=list)
    stderr: str = ""


class PolicyRuleOutcome(BaseModel):
    rule_id: str
    label: str
    status: PolicyRuleStatus
    measured_value: str
    threshold: str
    detail: str


class PolicyDecision(BaseModel):
    action: PolicyAction
    reason: str
    rules: list[PolicyRuleOutcome] = Field(default_factory=list)
    triggered_rules: list[str] = Field(default_factory=list)


class TraceSpan(BaseModel):
    span_id: str
    parent_span_id: str | None = None
    node_name: str
    label: str
    category: SpanCategory
    engine: str
    status: SpanStatus
    start_offset_ms: int = 0
    duration_ms: int = 0
    tokens: int | None = None
    idempotency_key: str | None = None
    dedup_status: DedupStatus = "N/A"
    http_status: int | None = None
    retry_attempt: int = 0
    fallback_triggered: bool = False
    input_payload: dict[str, Any] | None = None
    output_payload: dict[str, Any] | None = None
    quarantined_diff: dict[str, Any] | None = None


class GuardrailEvent(BaseModel):
    timestamp: str
    stage: str
    kind: Literal["ssrf", "prompt_injection", "secret_redaction", "policy"]
    severity: Literal["info", "warning", "danger"]
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class InterruptPayload(BaseModel):
    thread_id: str
    checkpoint_id: str | None = None
    trigger_reason: str
    triggered_rules: list[str] = Field(default_factory=list)
    diff_preview: str = ""
    policy_decision: PolicyDecision | None = None


class DagNodeState(BaseModel):
    status: DagNodeStatus = "idle"
    latency_ms: int | None = None
    detail: str | None = None


class StructuredError(BaseModel):
    status_code: int
    code: str
    message: str
    detail: str | None = None


class RunSnapshot(BaseModel):
    thread_id: str
    repo_url: str
    status: RunStatus
    chaos_config: ChaosConfig
    dag_nodes: dict[str, DagNodeState] = Field(default_factory=dict)
    retry_count: int = 0
    hitl_replan_count: int = 0
    active_model: str | None = None
    fallback_active: bool = False
    total_tokens: int = 0
    elapsed_ms: int = 0
    github_rate_limit: GitHubRateLimit = Field(default_factory=GitHubRateLimit)
    spans: list[TraceSpan] = Field(default_factory=list)
    incident_brief: IncidentBrief | None = None
    osv_advisories: list[OsvAdvisory] = Field(default_factory=list)
    candidate_patch: CandidatePatch | None = None
    verification_history: list[VerificationReport] = Field(default_factory=list)
    policy_decision: PolicyDecision | None = None
    postmortem_markdown: str | None = None
    guardrail_events: list[GuardrailEvent] = Field(default_factory=list)
    interrupt_payload: InterruptPayload | None = None
    error: StructuredError | None = None
    last_seq: int = 0
