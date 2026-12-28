from __future__ import annotations

import logging
import re

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----")),
    ("github_pat_classic", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("github_pat_fine_grained", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b")),
    ("openai_or_sk_key", re.compile(r"\bsk-[A-Za-z0-9\-_]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("postgres_uri", re.compile(r"postgres(?:ql)?://[^\s'\"`]+", re.IGNORECASE)),
]


def scan_secrets(text: str) -> list[str]:
    """Return sorted unique secret pattern names found in text."""
    if not text:
        return []
    hits: set[str] = set()
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            hits.add(name)
    return sorted(hits)


def redact_secrets(text: str) -> tuple[str, list[str]]:
    """Redact matching secrets in place and return (redacted_text, matched_types)."""
    if not text:
        return "", []
    redacted = text
    matched: list[str] = []
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(redacted):
            matched.append(name)
            redacted = pattern.sub(f"[REDACTED_{name.upper()}]", redacted)
    return redacted, sorted(set(matched))


class SecretRedactingLogFilter(logging.Filter):
    """Logging filter that scrubs credentials/URIs from every emitted log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg, _ = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v)[0] if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a)[0] if isinstance(a, str) else a
                    for a in record.args
                )
        return True


def install_secret_redacting_log_filter() -> None:
    """Attach SecretRedactingLogFilter idempotently to the root and app loggers."""
    root = logging.getLogger()
    if not any(isinstance(f, SecretRedactingLogFilter) for f in root.filters):
        root.addFilter(SecretRedactingLogFilter())
    for handler in root.handlers:
        if not any(isinstance(f, SecretRedactingLogFilter) for f in handler.filters):
            handler.addFilter(SecretRedactingLogFilter())
