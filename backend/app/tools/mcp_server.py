from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from app.config import get_settings
from app.security.ssrf import validate_github_url
from app.tools.github_tool import MAX_FILE_BYTES, GitHubClient
from app.tools.http_client import create_async_http_client
from app.tools.osv_tool import OsvClient
from app.tools.sandbox_verifier import verify_unified_diff_in_sandbox

MAX_MCP_MANIFESTS = 5
MAX_MCP_SANDBOX_FILES = 10
MAX_MCP_DIFF_BYTES = 64 * 1024

mcp = FastMCP("TraceMedic Read-Only MCP Tools")


@mcp.tool()
async def fetch_github_issue(repo_url: str) -> dict[str, Any]:
    """Fetch a public GitHub issue and repository metadata (read-only, SSRF-guarded)."""
    target = validate_github_url(repo_url)
    settings = get_settings()
    async with create_async_http_client(settings.http_timeout_seconds) as client:
        gh = GitHubClient(client, github_token=settings.github_token)
        repo_meta, _, _ = await gh.fetch_repo_metadata(target.owner, target.repo)
        issue, _, _ = await gh.fetch_issue(target.owner, target.repo, target.issue_number)
        return {
            "repo": repo_meta,
            "issue": issue,
            "rate_limit": gh.last_rate_limit.model_dump(mode="json"),
        }


@mcp.tool()
async def fetch_github_file(repo_url: str, path: str, ref: str | None = None) -> dict[str, Any]:
    """Fetch a single read-only UTF-8 file (<= 60 KB) from a public GitHub repository."""
    target = validate_github_url(repo_url)
    if (
        not path
        or len(path) > 300
        or "\x00" in path
        or "\\" in path
        or path.startswith("/")
        or any(seg in {"", ".", ".."} for seg in path.split("/"))
    ):
        raise ValueError("Invalid relative file path.")
    settings = get_settings()
    async with create_async_http_client(settings.http_timeout_seconds) as client:
        gh = GitHubClient(client, github_token=settings.github_token)
        file_data, _, _ = await gh.fetch_file_content(target.owner, target.repo, path, ref=ref)
        return file_data


@mcp.tool()
async def query_osv_vulnerabilities(manifests: dict[str, str]) -> dict[str, Any]:
    """Parse manifests (<= 5 files, <= 60 KB each) and query live OSV.dev."""
    if len(manifests) > MAX_MCP_MANIFESTS:
        raise ValueError(f"Too many manifests ({len(manifests)} > {MAX_MCP_MANIFESTS}).")
    for name, content in manifests.items():
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError(f"Manifest '{name}' exceeds {MAX_FILE_BYTES} bytes limit.")
    settings = get_settings()
    async with create_async_http_client(settings.http_timeout_seconds) as client:
        osv = OsvClient(client)
        result, _, _ = await osv.query_manifests(manifests)
        return result


@mcp.tool()
async def verify_unified_diff_sandbox(
    original_files: dict[str, str],
    unified_diff: str,
) -> dict[str, Any]:
    """Apply a unified diff in an ephemeral tempdir jail and run AST, ruff lint, and secret checks."""
    if len(original_files) > MAX_MCP_SANDBOX_FILES:
        raise ValueError(f"Too many files ({len(original_files)} > {MAX_MCP_SANDBOX_FILES}).")
    if len(unified_diff.encode("utf-8")) > MAX_MCP_DIFF_BYTES:
        raise ValueError(f"Unified diff exceeds {MAX_MCP_DIFF_BYTES} bytes limit.")
    report = await verify_unified_diff_in_sandbox(
        original_files=original_files,
        unified_diff=unified_diff,
        attempt=1,
    )
    return report.model_dump(mode="json")


mcp_http_app = mcp.http_app(path="/", transport="streamable-http")
