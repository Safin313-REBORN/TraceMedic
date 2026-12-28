export type RunStatus =
  | "idle"
  | "queued"
  | "running"
  | "interrupted"
  | "completed"
  | "blocked"
  | "failed"
  | "cancelled";

export type DagNodeStatus =
  | "idle"
  | "running"
  | "retrying"
  | "interrupted"
  | "completed"
  | "blocked"
  | "failed";

export type SpanCategory = "node" | "tool" | "llm" | "guardrail";
export type SpanStatus = "running" | "completed" | "warning" | "failed" | "blocked" | "interrupted";
export type DedupStatus = "MISS" | "HIT" | "N/A";
export type PolicyAction = "ALLOW" | "ESCALATE" | "BLOCK";
export type PolicyRuleStatus = "PASS" | "ESCALATE" | "BLOCK";

export interface ChaosConfig {
  inject_429: boolean;
  inject_timeout: boolean;
  inject_prompt_injection: boolean;
}

export interface PresetItem {
  id: string;
  label: string;
  scenario: string;
  repo_url: string;
  description: string;
  highlights: string[];
}

export interface GitHubRateLimit {
  remaining: number | null;
  limit: number | null;
  reset_at: number | null;
}

export interface HealthReadyResponse {
  status: "ok" | "degraded";
  postgres: "ok" | "error";
  checkpointer: "ok" | "error";
  llm_configured: boolean;
  models: {
    fast: string;
    reasoning: string;
    fallback: string;
  };
  github_rate_limit: GitHubRateLimit;
}

export interface CitedSourceLine {
  path: string;
  line_start: number;
  line_end: number;
  github_url: string;
  reason: string;
}

export interface IncidentBrief {
  error_class: string;
  root_cause: string;
  confidence: number;
  suspected_files: string[];
  manifest_files: string[];
  cited_lines: CitedSourceLine[];
}

export interface OsvAdvisory {
  id: string;
  summary: string;
  package: string;
  ecosystem: string;
  installed_version: string;
  fixed_version: string | null;
  severity: string;
  osv_url: string;
}

export interface CandidatePatch {
  target_files: string[];
  unified_diff: string;
  rationale: string;
  rollback_steps: string[];
}

export interface RuffDiagnostic {
  code?: string;
  message?: string;
  line?: number;
  column?: number;
}

export interface VerificationReport {
  attempt: number;
  passed: boolean;
  ast_ok: boolean;
  lint_ok: boolean;
  secret_scan_ok: boolean;
  diff_apply_ok: boolean;
  errors: string[];
  ruff_diagnostics: RuffDiagnostic[];
  stderr: string;
}

export interface PolicyRuleOutcome {
  rule_id: string;
  label: string;
  status: PolicyRuleStatus;
  measured_value: string;
  threshold: string;
  detail: string;
}

export interface PolicyDecision {
  action: PolicyAction;
  reason: string;
  rules: PolicyRuleOutcome[];
  triggered_rules: string[];
}

export interface QuarantinedSnippet {
  pattern: string;
  original: string;
  replacement: string;
}

export interface TraceSpan {
  span_id: string;
  parent_span_id: string | null;
  node_name: string;
  label: string;
  category: SpanCategory;
  engine: string;
  status: SpanStatus;
  start_offset_ms: number;
  duration_ms: number;
  tokens: number | null;
  idempotency_key: string | null;
  dedup_status: DedupStatus;
  http_status: number | null;
  retry_attempt: number;
  fallback_triggered: boolean;
  input_payload: Record<string, unknown> | null;
  output_payload: Record<string, unknown> | null;
  quarantined_diff: {
    matched_patterns?: string[];
    snippets?: QuarantinedSnippet[];
  } | null;
}

export interface GuardrailEvent {
  timestamp: string;
  stage: string;
  kind: "ssrf" | "prompt_injection" | "secret_redaction" | "policy";
  severity: "info" | "warning" | "danger";
  message: string;
  details: Record<string, unknown>;
}

export interface InterruptPayload {
  thread_id: string;
  checkpoint_id: string | null;
  trigger_reason: string;
  triggered_rules: string[];
  diff_preview: string;
  policy_decision: PolicyDecision | null;
}

export interface DagNodeState {
  status: DagNodeStatus;
  latency_ms: number | null;
  detail: string | null;
}

export interface StructuredError {
  status_code: number;
  code: string;
  message: string;
  detail?: string | null;
}

export interface RunSnapshot {
  thread_id: string;
  repo_url: string;
  status: RunStatus;
  chaos_config: ChaosConfig;
  dag_nodes: Record<string, DagNodeState>;
  retry_count: number;
  hitl_replan_count: number;
  active_model: string | null;
  fallback_active: boolean;
  total_tokens: number;
  elapsed_ms: number;
  github_rate_limit: GitHubRateLimit;
  spans: TraceSpan[];
  incident_brief: IncidentBrief | null;
  osv_advisories: OsvAdvisory[];
  candidate_patch: CandidatePatch | null;
  verification_history: VerificationReport[];
  policy_decision: PolicyDecision | null;
  postmortem_markdown: string | null;
  guardrail_events: GuardrailEvent[];
  interrupt_payload: InterruptPayload | null;
  error: StructuredError | null;
  last_seq: number;
}

export interface RunSummaryItem {
  thread_id: string;
  repo_url: string;
  status: RunStatus;
  created_at: string | null;
}

export type StreamConnectionState = "idle" | "connected" | "reconnecting";

export const EMPTY_DAG_NODES: Record<string, DagNodeState> = {
  intake: { status: "idle", latency_ms: null, detail: null },
  triage: { status: "idle", latency_ms: null, detail: null },
  code_reader: { status: "idle", latency_ms: null, detail: null },
  osv_audit: { status: "idle", latency_ms: null, detail: null },
  patch_verifier: { status: "idle", latency_ms: null, detail: null },
  policy_gate: { status: "idle", latency_ms: null, detail: null },
};
