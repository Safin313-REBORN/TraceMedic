from __future__ import annotations

from datetime import UTC, datetime

from app.schemas import (
    CandidatePatch,
    GuardrailEvent,
    IncidentBrief,
    OsvAdvisory,
    PolicyDecision,
    VerificationReport,
)
from app.security.redactor import redact_secrets


def build_postmortem_markdown(
    *,
    thread_id: str,
    repo_url: str,
    status: str,
    incident_brief: IncidentBrief | None,
    osv_advisories: list[OsvAdvisory],
    candidate_patch: CandidatePatch | None,
    verification_history: list[VerificationReport],
    policy_decision: PolicyDecision | None,
    guardrail_events: list[GuardrailEvent],
    human_decision: dict | None = None,
    total_tokens: int = 0,
    retry_count: int = 0,
    osv_degraded: bool = False,
    osv_degraded_reason: str | None = None,
) -> str:
    """Assemble a grounded, secret-redacted Markdown incident postmortem."""
    ts = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%SZ")
    lines = [
        "# TraceMedic Incident Postmortem",
        "",
        f"- **Thread ID:** `{thread_id}`",
        f"- **Target:** {repo_url}",
        f"- **Final Status:** `{status.upper()}`",
        f"- **Generated At:** `{ts}`",
        f"- **Verification Retries:** `{retry_count}`",
        f"- **Total Tokens:** `{total_tokens}`",
        "",
        "## 1. Incident Summary & Root Cause",
    ]
    if incident_brief:
        lines.extend(
            [
                f"- **Error Class:** `{incident_brief.error_class}`",
                f"- **Confidence:** `{incident_brief.confidence:.2f}`",
                "",
                incident_brief.root_cause,
                "",
            ]
        )
        if incident_brief.cited_lines:
            lines.append("### Cited Source Locations")
            for cite in incident_brief.cited_lines:
                lines.append(
                    f"- [`{cite.path}:{cite.line_start}-{cite.line_end}`]({cite.github_url}) — {cite.reason}"
                )
            lines.append("")
    else:
        lines.append("No structured incident brief was generated.\n")

    lines.append("## 2. Live OSV.dev Supply-Chain Correlation")
    if osv_degraded:
        lines.append(
            f"> **WARNING (Degraded Mode):** Live OSV.dev correlation failed ({osv_degraded_reason or 'upstream outage'}). "
            "Vulnerability results below are incomplete; re-run when api.osv.dev recovers.\n"
        )
    if osv_advisories:
        lines.extend(
            [
                "| Advisory ID | Package | Ecosystem | Installed | Fixed In | Severity |",
                "|---|---|---|---|---|---|",
            ]
        )
        for adv in osv_advisories:
            lines.append(
                f"| [{adv.id}]({adv.osv_url}) | `{adv.package}` | `{adv.ecosystem}` | "
                f"`{adv.installed_version}` | `{adv.fixed_version or '—'}` | `{adv.severity}` |"
            )
        lines.append("")
    else:
        lines.append("0 known advisories returned by OSV.dev for parsed manifests.\n")

    lines.append("## 3. Sandboxed Patch Verification History")
    if verification_history:
        for rep in verification_history:
            verdict = "PASS" if rep.passed else "FAIL"
            lines.append(
                f"- **Attempt {rep.attempt}:** `{verdict}` "
                f"(Diff Apply: `{rep.diff_apply_ok}`, AST: `{rep.ast_ok}`, "
                f"Ruff: `{rep.lint_ok}`, Secret Scan: `{rep.secret_scan_ok}`)"
            )
            if rep.stderr:
                lines.append(f"  - stderr: `{rep.stderr.splitlines()[0][:180]}`")
        lines.append("")
    else:
        lines.append("No verification attempts recorded.\n")

    lines.append("## 4. Deterministic Policy Gate")
    if policy_decision:
        lines.append(f"- **Action:** `{policy_decision.action}` — {policy_decision.reason}")
        lines.append("")
        lines.extend(
            [
                "| Rule | Status | Measured | Threshold |",
                "|---|---|---|---|",
            ]
        )
        for r in policy_decision.rules:
            lines.append(f"| {r.label} | `{r.status}` | `{r.measured_value}` | `{r.threshold}` |")
        lines.append("")
    if human_decision:
        verdict = "APPROVED" if human_decision.get("approved") else "REJECTED"
        fb = human_decision.get("feedback") or "None"
        lines.append(f"- **HITL Decision:** `{verdict}` (Feedback: {fb})")
        lines.append("")

    if guardrail_events:
        lines.append("## 5. Guardrail Audit Log")
        for ev in guardrail_events:
            lines.append(f"- `[{ev.severity.upper()}]` **{ev.kind}** ({ev.stage}): {ev.message}")
        lines.append("")

    lines.append("## 6. Remediation Rationale & Rollback Steps")
    if candidate_patch:
        lines.append(candidate_patch.rationale)
        lines.append("")
        if candidate_patch.rollback_steps:
            for step in candidate_patch.rollback_steps:
                lines.append(f"1. {step}")
        else:
            lines.append("1. Revert the proposed commit or discard the unified diff prior to merging.")
    else:
        lines.append("No patch applied or generated.")

    markdown = "\n".join(lines).strip() + "\n"
    redacted, _ = redact_secrets(markdown)
    return redacted
