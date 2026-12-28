from __future__ import annotations

import base64
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from app.schemas import GitHubRateLimit
from app.tools.http_client import ChaosTimeoutTracker, CircuitBreaker, request_with_retry

logger = logging.getLogger(__name__)
GITHUB_API_BASE = "https://api.github.com"
MAX_FILE_BYTES = 60 * 1024
MAX_TREE_PATHS = 300


class GitHubApiError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class GitHubClient:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        *,
        github_token: str | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        timeout_tracker: ChaosTimeoutTracker | None = None,
    ) -> None:
        self.http_client = http_client
        self.github_token = (github_token or "").strip() or None
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self.timeout_tracker = timeout_tracker or ChaosTimeoutTracker()
        self.last_rate_limit = GitHubRateLimit()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "TraceMedic/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.github_token:
            headers["Authorization"] = f"Bearer {self.github_token}"
        return headers

    def _update_rate_limit(self, resp: httpx.Response) -> None:
        rem = resp.headers.get("x-ratelimit-remaining")
        lim = resp.headers.get("x-ratelimit-limit")
        rst = resp.headers.get("x-ratelimit-reset")
        if rem is not None or lim is not None:
            self.last_rate_limit = GitHubRateLimit(
                remaining=int(rem) if rem and rem.isdigit() else self.last_rate_limit.remaining,
                limit=int(lim) if lim and lim.isdigit() else self.last_rate_limit.limit,
                reset_at=int(rst) if rst and rst.isdigit() else self.last_rate_limit.reset_at,
            )

    async def _get(
        self,
        path: str,
        *,
        thread_id: str = "global",
        inject_timeout: bool = False,
        on_retry_event: Callable[[int, str, int | None], Awaitable[None]] | None = None,
    ) -> tuple[Any, int, int]:
        url = f"{GITHUB_API_BASE}{path}"
        resp, retry_count = await request_with_retry(
            self.http_client,
            "GET",
            url,
            tool_name="github_api",
            thread_id=thread_id,
            inject_timeout=inject_timeout,
            timeout_tracker=self.timeout_tracker,
            circuit_breaker=self.circuit_breaker,
            headers=self._headers(),
            on_retry_event=on_retry_event,
        )
        self._update_rate_limit(resp)
        if resp.status_code >= 400:
            rem = resp.headers.get("x-ratelimit-remaining")
            rst = resp.headers.get("x-ratelimit-reset")
            if resp.status_code in {403, 429} and rem == "0":
                reset_str = rst or "unknown"
                if rst and rst.isdigit():
                    iso = datetime.fromtimestamp(int(rst), tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                    reset_str = f"{rst} ({iso})"
                raise GitHubApiError(
                    429,
                    f"GitHub API rate limit exhausted (remaining=0). Resets at {reset_str}. "
                    "Configure a read-only GITHUB_TOKEN for 5,000 req/hr.",
                )
            detail = resp.text[:300]
            try:
                body = resp.json()
                detail = body.get("message", detail)
            except (ValueError, KeyError, TypeError) as exc:
                logger.debug("Non-JSON GitHub error body: %s", exc)
            raise GitHubApiError(resp.status_code, f"GitHub API HTTP {resp.status_code}: {detail}")
        return resp.json(), resp.status_code, retry_count

    async def fetch_rate_limit(self) -> GitHubRateLimit:
        try:
            data, _, _ = await self._get("/rate_limit")
            core = (data.get("resources") or {}).get("core") or {}
            self.last_rate_limit = GitHubRateLimit(
                remaining=core.get("remaining"),
                limit=core.get("limit"),
                reset_at=core.get("reset"),
            )
        except (GitHubApiError, httpx.HTTPError, ValueError) as exc:
            logger.debug("GitHub rate_limit probe skipped: %s", exc)
        return self.last_rate_limit

    async def fetch_repo_metadata(
        self,
        owner: str,
        repo: str,
        *,
        thread_id: str = "global",
        inject_timeout: bool = False,
        on_retry_event: Callable[[int, str, int | None], Awaitable[None]] | None = None,
    ) -> tuple[dict[str, Any], int, int]:
        data, status, retries = await self._get(
            f"/repos/{owner}/{repo}",
            thread_id=thread_id,
            inject_timeout=inject_timeout,
            on_retry_event=on_retry_event,
        )
        summary = {
            "full_name": data.get("full_name", f"{owner}/{repo}"),
            "default_branch": data.get("default_branch", "main"),
            "language": data.get("language"),
            "description": data.get("description") or "",
            "html_url": data.get("html_url", f"https://github.com/{owner}/{repo}"),
            "stargazers_count": data.get("stargazers_count", 0),
            "private": bool(data.get("private", False)),
        }
        if summary["private"]:
            raise GitHubApiError(403, "Private repositories are not permitted.")
        return summary, status, retries

    async def fetch_issue(
        self,
        owner: str,
        repo: str,
        issue_number: int | None = None,
        *,
        thread_id: str = "global",
        inject_timeout: bool = False,
        on_retry_event: Callable[[int, str, int | None], Awaitable[None]] | None = None,
    ) -> tuple[dict[str, Any], int, int]:
        if issue_number is not None:
            data, status, retries = await self._get(
                f"/repos/{owner}/{repo}/issues/{issue_number}",
                thread_id=thread_id,
                inject_timeout=inject_timeout,
                on_retry_event=on_retry_event,
            )
            return (
                {
                    "number": data.get("number", issue_number),
                    "title": data.get("title") or "",
                    "body": data.get("body") or "",
                    "state": data.get("state") or "open",
                    "html_url": data.get("html_url") or f"https://github.com/{owner}/{repo}/issues/{issue_number}",
                    "labels": [lb.get("name", "") for lb in (data.get("labels") or []) if isinstance(lb, dict)],
                },
                status,
                retries,
            )

        items, status, retries = await self._get(
            f"/repos/{owner}/{repo}/issues?state=open&per_page=10",
            thread_id=thread_id,
            inject_timeout=inject_timeout,
            on_retry_event=on_retry_event,
        )
        chosen = next((i for i in items if isinstance(i, dict) and "pull_request" not in i), None)
        if not chosen:
            return (
                {
                    "number": 0,
                    "title": f"Repository health & supply-chain audit for {owner}/{repo}",
                    "body": "No open non-PR issue returned; running repository inspection and OSV.dev audit.",
                    "state": "open",
                    "html_url": f"https://github.com/{owner}/{repo}",
                    "labels": [],
                },
                status,
                retries,
            )
        return (
            {
                "number": chosen.get("number", 0),
                "title": chosen.get("title") or "",
                "body": chosen.get("body") or "",
                "state": chosen.get("state") or "open",
                "html_url": chosen.get("html_url") or f"https://github.com/{owner}/{repo}",
                "labels": [lb.get("name", "") for lb in (chosen.get("labels") or []) if isinstance(lb, dict)],
            },
            status,
            retries,
        )

    async def fetch_pull_request(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        *,
        thread_id: str = "global",
        inject_timeout: bool = False,
        on_retry_event: Callable[[int, str, int | None], Awaitable[None]] | None = None,
    ) -> tuple[dict[str, Any], int, int]:
        pr_data, status, retries = await self._get(
            f"/repos/{owner}/{repo}/pulls/{pr_number}",
            thread_id=thread_id,
            inject_timeout=inject_timeout,
            on_retry_event=on_retry_event,
        )
        changed_files: list[str] = []
        try:
            files_data, _, _ = await self._get(
                f"/repos/{owner}/{repo}/pulls/{pr_number}/files?per_page=20",
                thread_id=thread_id,
            )
            if isinstance(files_data, list):
                changed_files = [
                    str(item["filename"])
                    for item in files_data
                    if isinstance(item, dict) and item.get("filename")
                ][:20]
        except (GitHubApiError, httpx.HTTPError, ValueError) as exc:
            logger.debug("Could not fetch PR #%s files for %s/%s: %s", pr_number, owner, repo, exc)
        return (
            {
                "number": pr_data.get("number", pr_number),
                "is_pr": True,
                "title": pr_data.get("title") or "",
                "body": pr_data.get("body") or "",
                "state": pr_data.get("state") or "open",
                "html_url": pr_data.get("html_url") or f"https://github.com/{owner}/{repo}/pull/{pr_number}",
                "labels": [lb.get("name", "") for lb in (pr_data.get("labels") or []) if isinstance(lb, dict)],
                "head_ref": (pr_data.get("head") or {}).get("ref") or "",
                "base_ref": (pr_data.get("base") or {}).get("ref") or "",
                "changed_files": changed_files,
            },
            status,
            retries,
        )

    async def fetch_repo_tree(
        self,
        owner: str,
        repo: str,
        default_branch: str,
        *,
        thread_id: str = "global",
    ) -> tuple[list[str], int, int]:
        data, status, retries = await self._get(
            f"/repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1",
            thread_id=thread_id,
        )
        paths = [
            item["path"]
            for item in (data.get("tree") or [])
            if isinstance(item, dict) and item.get("type") == "blob" and "path" in item
        ]
        return paths[:MAX_TREE_PATHS], status, retries

    async def fetch_file_content(
        self,
        owner: str,
        repo: str,
        path: str,
        ref: str | None = None,
        *,
        thread_id: str = "global",
    ) -> tuple[dict[str, Any], int, int]:
        suffix = f"?ref={ref}" if ref else ""
        data, status, retries = await self._get(
            f"/repos/{owner}/{repo}/contents/{path.lstrip('/')}{suffix}",
            thread_id=thread_id,
        )
        if not isinstance(data, dict) or data.get("type") != "file":
            raise GitHubApiError(400, f"Path '{path}' is not a regular file.")
        size = int(data.get("size") or 0)
        if size > MAX_FILE_BYTES:
            raw_b64 = data.get("content") or ""
            decoded = base64.b64decode(raw_b64).decode("utf-8", errors="replace")[:MAX_FILE_BYTES] if raw_b64 else ""
            truncated = True
        else:
            raw_b64 = data.get("content") or ""
            decoded = base64.b64decode(raw_b64).decode("utf-8", errors="replace")
            truncated = False
        return (
            {
                "path": data.get("path", path),
                "sha": data.get("sha", ""),
                "size": size,
                "truncated": truncated,
                "html_url": data.get("html_url") or f"https://github.com/{owner}/{repo}/blob/{ref or 'HEAD'}/{path}",
                "content": decoded,
            },
            status,
            retries,
        )

    async def fetch_recent_commits(
        self,
        owner: str,
        repo: str,
        limit: int = 5,
        *,
        thread_id: str = "global",
    ) -> tuple[list[dict[str, Any]], int, int]:
        data, status, retries = await self._get(
            f"/repos/{owner}/{repo}/commits?per_page={limit}",
            thread_id=thread_id,
        )
        commits: list[dict[str, Any]] = []
        for item in data if isinstance(data, list) else []:
            commit_obj = item.get("commit") or {}
            msg = (commit_obj.get("message") or "").splitlines()[0][:140]
            commits.append(
                {
                    "sha": (item.get("sha") or "")[:7],
                    "message": msg,
                    "author": ((commit_obj.get("author") or {}).get("name") or ""),
                    "date": ((commit_obj.get("author") or {}).get("date") or ""),
                    "html_url": item.get("html_url") or "",
                }
            )
        return commits, status, retries
