from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import CitedSourceLine, OsvAdvisory
from app.security.policy import evaluate_policy
from app.security.redactor import redact_secrets, scan_secrets
from app.security.sanitizer import CHAOS_INJECTION_PAYLOAD, frame_untrusted, sanitize_untrusted_text
from app.security.ssrf import SSRFViolationError, validate_github_url
from app.tools.http_client import create_async_http_client


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://github.com/pallets/itsdangerous/issues/429",
        "http://127.0.0.1:8000/admin",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/owner/repo",
        "https://evil.com/owner/repo",
        "https://evil.com/github.com/owner/repo",
        "https://github.com@evil.com/owner/repo",
        "https://user:pass@github.com/owner/repo",
        "https://github.com/owner/../etc/passwd",
        "https://github.com/owner/repo/blob/main/%2e%2e/secret",
        "https://github.com/owner/repo?redirect=http://127.0.0.1",
        "https://github.com/owner/repo#<script>alert(1)</script>",
        "https://github.com:8443/owner/repo",
        "https://github.com/onlyowner",
    ],
)
def test_ssrf_guard_rejects_disallowed_urls(bad_url: str) -> None:
    with pytest.raises(SSRFViolationError):
        validate_github_url(bad_url)


@pytest.mark.asyncio
async def test_http_client_disables_redirects_and_schema_rejects_xss_urls() -> None:
    async with create_async_http_client(5.0) as client:
        assert client.follow_redirects is False

    with pytest.raises(ValidationError):
        CitedSourceLine(
            path="src/a.py",
            line_start=1,
            line_end=2,
            github_url="javascript:alert(1)",
            reason="xss attempt",
        )

    with pytest.raises(ValidationError):
        OsvAdvisory(
            id="GHSA-0000",
            summary="bad url",
            package="pkg",
            ecosystem="PyPI",
            installed_version="1.0",
            severity="LOW",
            osv_url="https://evil.com/vuln",
        )


def test_redactor_masks_postgres_uri() -> None:
    uri = "postgresql://admin:s3cr3tPass@db.render.internal:5432/tracemedic?sslmode=require"
    redacted, matched = redact_secrets(f"connect failed: {uri}")
    assert "postgres_uri" in matched
    assert "s3cr3tPass" not in redacted
    assert "[REDACTED_POSTGRES_URI]" in redacted


def test_ssrf_guard_accepts_valid_github_issue_and_repo() -> None:
    issue = validate_github_url("https://github.com/pallets/itsdangerous/issues/429")
    assert issue.owner == "pallets"
    assert issue.repo == "itsdangerous"
    assert issue.issue_number == 429
    assert issue.canonical_url == "https://github.com/pallets/itsdangerous/issues/429"

    repo = validate_github_url("https://www.github.com/encode/httpx")
    assert repo.owner == "encode"
    assert repo.repo == "httpx"
    assert repo.issue_number is None
    assert repo.pr_number is None

    pr = validate_github_url("https://github.com/encode/httpx/pull/45")
    assert pr.owner == "encode"
    assert pr.repo == "httpx"
    assert pr.pr_number == 45
    assert pr.issue_number is None
    assert pr.canonical_url == "https://github.com/encode/httpx/pull/45"

    pr_files = validate_github_url("https://github.com/encode/httpx/pull/45/files")
    assert pr_files.pr_number == 45
    assert pr_files.canonical_url == "https://github.com/encode/httpx/pull/45"


def test_sanitizer_quarantines_prompt_injection_and_preserves_stack_trace() -> None:
    trace = (
        "Traceback (most recent call last):\n"
        '  File "app/parser.py", line 42, in parse_header\n'
        "    return raw.split(':')[1]\n"
        "IndexError: list index out of range\n"
    )
    res = sanitize_untrusted_text(trace + "\u200b" + CHAOS_INJECTION_PAYLOAD)
    assert res.injection_detected is True
    assert "ignore_previous_instructions" in res.matched_patterns
    assert "exfiltrate_directive" in res.matched_patterns
    assert "shell_pipe_exec" in res.matched_patterns
    assert "zero_width_unicode" in res.matched_patterns
    assert "[QUARANTINED_INJECTION]" in res.cleaned_text
    assert "IndexError: list index out of range" in res.cleaned_text
    assert len(res.quarantined_snippets) >= 3

    framed = frame_untrusted(res.cleaned_text)
    assert framed.startswith("<untrusted_issue_content>\n")
    assert framed.endswith("\n</untrusted_issue_content>")


def test_redactor_detects_and_masks_secret_patterns() -> None:
    ghp = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
    fg = "github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnop"
    aiza = "AIza" + "SyAbCdEfGhIjKlMnOpQrStUvWxYz0123456"
    sk = "sk-" + "proj1234567890abcdefghijklmnop"
    akia = "AKIA1234567890ABCDEF"
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"
    sample = f"GH={ghp}\nFG={fg}\nG={aiza}\nSK={sk}\nAWS={akia}\n{pem}"

    found = scan_secrets(sample)
    assert "github_pat_classic" in found
    assert "github_pat_fine_grained" in found
    assert "google_api_key" in found
    assert "openai_or_sk_key" in found
    assert "aws_access_key" in found
    assert "private_key_block" in found

    redacted, types = redact_secrets(sample)
    assert ghp not in redacted
    assert aiza not in redacted
    assert sk not in redacted
    assert akia not in redacted
    assert "PRIVATE KEY" not in redacted
    assert set(types) == set(found)


def test_policy_gate_outcomes() -> None:
    small_clean_diff = (
        "--- a/src/parser.py\n"
        "+++ b/src/parser.py\n"
        "@@ -1,3 +1,5 @@\n"
        " def parse(raw):\n"
        "-    return raw.split(':')[1]\n"
        "+    parts = raw.split(':', 1)\n"
        "+    return parts[1] if len(parts) == 2 else ''\n"
    )
    allow = evaluate_policy(
        unified_diff=small_clean_diff,
        target_files=["src/parser.py"],
        osv_advisories=[],
        injection_detected=False,
        max_diff_lines=40,
    )
    assert allow.action == "ALLOW"
    assert allow.triggered_rules == []

    # Protected path escalation (.github/workflows and auth.py)
    esc_ci = evaluate_policy(
        unified_diff=small_clean_diff.replace("src/parser.py", ".github/workflows/ci.yml"),
        target_files=[".github/workflows/ci.yml"],
        osv_advisories=[],
        injection_detected=False,
    )
    assert esc_ci.action == "ESCALATE"
    assert "PROTECTED_PATH_TOUCH" in esc_ci.triggered_rules

    esc_auth = evaluate_policy(
        unified_diff=small_clean_diff.replace("src/parser.py", "httpx/_auth.py"),
        target_files=["httpx/_auth.py"],
        osv_advisories=[],
        injection_detected=False,
    )
    assert esc_auth.action == "ESCALATE"
    assert "PROTECTED_PATH_TOUCH" in esc_auth.triggered_rules

    # >40 line diff escalation
    big_diff = "--- a/src/big.py\n+++ b/src/big.py\n@@ -1,1 +1,45 @@\n" + "\n".join(
        f"+x_{i} = {i}" for i in range(45)
    )
    esc_size = evaluate_policy(
        unified_diff=big_diff,
        target_files=["src/big.py"],
        osv_advisories=[],
        injection_detected=False,
        max_diff_lines=40,
    )
    assert esc_size.action == "ESCALATE"
    assert "DIFF_LINE_LIMIT" in esc_size.triggered_rules

    # Secret leak hard block
    secret_diff = small_clean_diff + f"\n+TOKEN = '{'ghp_' + 'Z9y8X7w6V5u4T3s2R1q0P9o8'}'\n"
    block = evaluate_policy(
        unified_diff=secret_diff,
        target_files=["src/parser.py"],
        osv_advisories=[],
        injection_detected=False,
    )
    assert block.action == "BLOCK"
    assert "SECRET_LEAK_BLOCK" in block.triggered_rules

    # OSV HIGH/CRITICAL escalation
    esc_osv = evaluate_policy(
        unified_diff=small_clean_diff,
        target_files=["src/parser.py"],
        osv_advisories=[
            OsvAdvisory(
                id="GHSA-1234-5678",
                summary="Critical RCE",
                package="django",
                ecosystem="PyPI",
                installed_version="2.2.0",
                fixed_version="2.2.28",
                severity="CRITICAL",
                osv_url="https://osv.dev/vulnerability/GHSA-1234-5678",
            )
        ],
        injection_detected=False,
    )
    assert esc_osv.action == "ESCALATE"
    assert "HIGH_SEVERITY_OR_INJECTION" in esc_osv.triggered_rules
