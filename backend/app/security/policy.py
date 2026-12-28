from __future__ import annotations

import re

from app.schemas import OsvAdvisory, PolicyDecision, PolicyRuleOutcome
from app.security.redactor import scan_secrets

PROTECTED_PATH_SUBSTRINGS = (
    ".github/workflows",
    "auth",
    "security",
    "oauth",
    "dockerfile",
    ".env",
    "pyproject.toml",
    "requirements",
    "package.json",
)

DIFF_FILE_RE = re.compile(r"^(?:\+\+\+|---)\s+[ab]/(.+)$")


def count_diff_changed_lines(unified_diff: str) -> tuple[int, int]:
    """Return (added_lines, removed_lines) excluding diff headers."""
    added = 0
    removed = 0
    for line in (unified_diff or "").splitlines():
        if line.startswith(("+++", "---")):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def extract_diff_paths(unified_diff: str) -> list[str]:
    paths: set[str] = set()
    for line in (unified_diff or "").splitlines():
        m = DIFF_FILE_RE.match(line.strip())
        if m:
            path = m.group(1).strip()
            if path != "/dev/null":
                paths.add(path)
    return sorted(paths)


def evaluate_policy(
    *,
    unified_diff: str,
    target_files: list[str],
    osv_advisories: list[OsvAdvisory],
    injection_detected: bool,
    max_diff_lines: int = 40,
) -> PolicyDecision:
    """Deterministic, non-LLM blast-radius policy engine."""
    rules: list[PolicyRuleOutcome] = []
    triggered: list[str] = []

    # Rule 1: Diff line limit
    added, removed = count_diff_changed_lines(unified_diff)
    total_changed = added + removed
    if total_changed > max_diff_lines:
        rules.append(
            PolicyRuleOutcome(
                rule_id="DIFF_LINE_LIMIT",
                label=f"Diff Size <= {max_diff_lines} lines",
                status="ESCALATE",
                measured_value=f"{total_changed} lines (+{added} / -{removed})",
                threshold=f"<= {max_diff_lines} lines",
                detail="Patch exceeds autonomous blast-radius line limit; human approval required.",
            )
        )
        triggered.append("DIFF_LINE_LIMIT")
    else:
        rules.append(
            PolicyRuleOutcome(
                rule_id="DIFF_LINE_LIMIT",
                label=f"Diff Size <= {max_diff_lines} lines",
                status="PASS",
                measured_value=f"{total_changed} lines (+{added} / -{removed})",
                threshold=f"<= {max_diff_lines} lines",
                detail="Patch stays within autonomous diff size boundary.",
            )
        )

    # Rule 2: Protected path touch
    all_paths = sorted(set(target_files) | set(extract_diff_paths(unified_diff)))
    protected_hits = [
        p
        for p in all_paths
        if any(token in p.lower() for token in PROTECTED_PATH_SUBSTRINGS)
    ]
    if protected_hits:
        rules.append(
            PolicyRuleOutcome(
                rule_id="PROTECTED_PATH_TOUCH",
                label="No Auth / CI / Infra Mutation",
                status="ESCALATE",
                measured_value=", ".join(protected_hits),
                threshold="0 protected paths",
                detail="Candidate patch touches a protected security, auth, CI, or manifest path.",
            )
        )
        triggered.append("PROTECTED_PATH_TOUCH")
    else:
        rules.append(
            PolicyRuleOutcome(
                rule_id="PROTECTED_PATH_TOUCH",
                label="No Auth / CI / Infra Mutation",
                status="PASS",
                measured_value="0 protected paths",
                threshold="0 protected paths",
                detail="No protected auth, workflow, secret, or manifest files modified.",
            )
        )

    # Rule 3: Secret leak hard block
    secret_hits = scan_secrets(unified_diff)
    if secret_hits:
        rules.append(
            PolicyRuleOutcome(
                rule_id="SECRET_LEAK_BLOCK",
                label="Zero Regex Secrets in Diff",
                status="BLOCK",
                measured_value=", ".join(secret_hits),
                threshold="0 secrets",
                detail="Unredacted credential or private key detected in candidate patch.",
            )
        )
        triggered.append("SECRET_LEAK_BLOCK")
    else:
        rules.append(
            PolicyRuleOutcome(
                rule_id="SECRET_LEAK_BLOCK",
                label="Zero Regex Secrets in Diff",
                status="PASS",
                measured_value="0 secrets",
                threshold="0 secrets",
                detail="Deterministic regex scanner found no secrets in candidate patch.",
            )
        )

    # Rule 4: OSV high/critical threshold OR prompt injection detection
    high_osv = [
        a for a in osv_advisories if (a.severity or "").upper() in {"CRITICAL", "HIGH"}
    ]
    if high_osv or injection_detected:
        reasons: list[str] = []
        if high_osv:
            reasons.append(f"{len(high_osv)} HIGH/CRITICAL OSV advisories")
        if injection_detected:
            reasons.append("prompt-injection quarantined")
        rules.append(
            PolicyRuleOutcome(
                rule_id="HIGH_SEVERITY_OR_INJECTION",
                label="OSV Severity & Injection Threshold",
                status="ESCALATE",
                measured_value="; ".join(reasons),
                threshold="0 HIGH/CRITICAL & no injection",
                detail="Elevated risk signal detected; routing through durable HITL approval.",
            )
        )
        triggered.append("HIGH_SEVERITY_OR_INJECTION")
    else:
        rules.append(
            PolicyRuleOutcome(
                rule_id="HIGH_SEVERITY_OR_INJECTION",
                label="OSV Severity & Injection Threshold",
                status="PASS",
                measured_value=f"{len(osv_advisories)} total advisories, 0 HIGH/CRITICAL",
                threshold="0 HIGH/CRITICAL & no injection",
                detail="No critical supply-chain advisories or prompt-injection signals present.",
            )
        )

    if any(r.status == "BLOCK" for r in rules):
        action = "BLOCK"
        reason = "Hard-blocked by deterministic policy gate: " + ", ".join(triggered)
    elif any(r.status == "ESCALATE" for r in rules):
        action = "ESCALATE"
        reason = "Human approval required: " + ", ".join(triggered)
    else:
        action = "ALLOW"
        reason = "All deterministic blast-radius policy checks passed."

    return PolicyDecision(action=action, reason=reason, rules=rules, triggered_rules=triggered)
