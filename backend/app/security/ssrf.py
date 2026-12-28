from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

ALLOWED_HOSTS = frozenset({"github.com", "www.github.com"})
SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
ALLOWED_FRAGMENT_RE = re.compile(r"^(?:issuecomment-\d+|L\d+(?:-L\d+)?)$")


class SSRFViolationError(ValueError):
    def __init__(self, message: str, code: str = "SSRF_BLOCKED") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class ParsedGitHubTarget:
    owner: str
    repo: str
    issue_number: int | None
    pr_number: int | None
    target_path: str | None
    ref: str | None
    canonical_url: str


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def validate_github_url(raw_url: str) -> ParsedGitHubTarget:
    """Strictly allow only public https://github.com/{owner}/{repo} URLs."""
    if not raw_url or not isinstance(raw_url, str):
        raise SSRFViolationError("Repository URL must be a non-empty string.")

    cleaned = raw_url.strip()
    if any(ch in cleaned for ch in ("\r", "\n", "\x00", "\\")):
        raise SSRFViolationError("URL contains forbidden control characters or backslashes.")

    parsed = urlparse(cleaned)

    if parsed.scheme.lower() != "https":
        raise SSRFViolationError(
            "SSRF Guardrail: Only https://github.com URLs are permitted (got scheme "
            f"'{parsed.scheme or 'none'}')."
        )

    if parsed.username or parsed.password:
        raise SSRFViolationError("SSRF Guardrail: Embedded credentials in URLs are prohibited.")

    if parsed.port is not None and parsed.port != 443:
        raise SSRFViolationError("SSRF Guardrail: Non-standard ports are prohibited.")

    if parsed.query:
        raise SSRFViolationError("SSRF Guardrail: Query parameters in GitHub target URLs are prohibited.")

    if parsed.fragment and not ALLOWED_FRAGMENT_RE.match(parsed.fragment):
        raise SSRFViolationError("SSRF Guardrail: Disallowed URL fragment detected.")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or _is_ip_literal(host) or host not in ALLOWED_HOSTS:
        raise SSRFViolationError(
            f"SSRF Guardrail: Host '{host or 'empty'}' is not allowed. "
            "Only public https://github.com repositories are permitted."
        )

    decoded_path = unquote(parsed.path)
    if ".." in decoded_path or "\\ " in decoded_path or "%2e" in parsed.path.lower():
        raise SSRFViolationError("SSRF Guardrail: Path traversal sequences are prohibited.")

    parts = [p for p in decoded_path.split("/") if p]
    if len(parts) < 2:
        raise SSRFViolationError(
            "URL must specify both owner and repository (https://github.com/{owner}/{repo})."
        )

    owner = parts[0]
    repo = parts[1].removesuffix(".git")
    if (
        owner in {".", ".."}
        or repo in {".", ".."}
        or not SEGMENT_RE.match(owner)
        or not SEGMENT_RE.match(repo)
    ):
        raise SSRFViolationError("SSRF Guardrail: Invalid GitHub owner or repository name.")

    issue_number: int | None = None
    pr_number: int | None = None
    target_path: str | None = None
    ref: str | None = None

    if len(parts) >= 4 and parts[2] == "issues":
        if not parts[3].isdigit():
            raise SSRFViolationError("Issue number must be a positive integer.")
        issue_number = int(parts[3])
        if issue_number <= 0:
            raise SSRFViolationError("Issue number must be a positive integer.")
        canonical_url = f"https://github.com/{owner}/{repo}/issues/{issue_number}"
    elif len(parts) >= 4 and parts[2] == "pull":
        if not parts[3].isdigit():
            raise SSRFViolationError("Pull request number must be a positive integer.")
        pr_number = int(parts[3])
        if pr_number <= 0:
            raise SSRFViolationError("Pull request number must be a positive integer.")
        canonical_url = f"https://github.com/{owner}/{repo}/pull/{pr_number}"
    elif len(parts) >= 5 and parts[2] == "blob":
        ref = parts[3]
        file_parts = parts[4:]
        if any(fp in {".", ".."} or "\x00" in fp for fp in file_parts):
            raise SSRFViolationError("SSRF Guardrail: Invalid target file path.")
        target_path = "/".join(file_parts)
        canonical_url = f"https://github.com/{owner}/{repo}/blob/{ref}/{target_path}"
    else:
        canonical_url = f"https://github.com/{owner}/{repo}"

    return ParsedGitHubTarget(
        owner=owner,
        repo=repo,
        issue_number=issue_number,
        pr_number=pr_number,
        target_path=target_path,
        ref=ref,
        canonical_url=canonical_url,
    )
