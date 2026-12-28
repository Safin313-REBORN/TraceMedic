from __future__ import annotations

import asyncio
import json
import logging
import re
import tomllib
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.schemas import OsvAdvisory
from app.tools.http_client import ChaosTimeoutTracker, CircuitBreaker, request_with_retry

logger = logging.getLogger(__name__)
OSV_QUERYBATCH_URL = "https://api.osv.dev/v1/querybatch"
OSV_VULN_URL = "https://api.osv.dev/v1/vulns"
MAX_QUERIES = 40
MAX_VULN_DETAILS = 10

REQ_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)(?:\[[^\]]+\])?\s*(==|>=|~=)\s*([0-9][A-Za-z0-9_.\-]*)")
GOMOD_REQ_RE = re.compile(r"^\s*([A-Za-z0-9.\-/_]+)\s+v([0-9][A-Za-z0-9.\-+]*)\s*$")


def parse_requirements_txt(content: str) -> list[dict[str, str]]:
    deps: list[dict[str, str]] = []
    for line in content.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped or stripped.startswith("-"):
            continue
        m = REQ_LINE_RE.match(stripped)
        if m:
            deps.append({"name": m.group(1), "version": m.group(3), "ecosystem": "PyPI"})
    return deps


def parse_pyproject_toml(content: str) -> list[dict[str, str]]:
    deps: list[dict[str, str]] = []
    try:
        data = tomllib.loads(content)
    except (tomllib.TOMLDecodeError, ValueError):
        return deps
    project_deps = (data.get("project") or {}).get("dependencies") or []
    for item in project_deps:
        if not isinstance(item, str):
            continue
        m = REQ_LINE_RE.match(item.strip())
        if m:
            deps.append({"name": m.group(1), "version": m.group(3), "ecosystem": "PyPI"})
    poetry_deps = ((data.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
    for name, spec in poetry_deps.items():
        if name.lower() == "python":
            continue
        ver = spec if isinstance(spec, str) else (spec.get("version") if isinstance(spec, dict) else None)
        if isinstance(ver, str):
            cleaned = ver.lstrip("^~>=<! ")
            if re.match(r"^\d+\.\d+", cleaned):
                deps.append({"name": name, "version": cleaned.split(",")[0].strip(), "ecosystem": "PyPI"})
    return deps


def parse_package_json(content: str) -> list[dict[str, str]]:
    deps: list[dict[str, str]] = []
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, ValueError):
        return deps
    for section in ("dependencies", "devDependencies"):
        block = data.get(section) or {}
        if not isinstance(block, dict):
            continue
        for name, spec in block.items():
            if not isinstance(spec, str):
                continue
            cleaned = spec.lstrip("^~>=< ").split(" ")[0].strip()
            if re.match(r"^\d+\.\d+", cleaned):
                deps.append({"name": name, "version": cleaned, "ecosystem": "npm"})
    return deps


def parse_go_mod(content: str) -> list[dict[str, str]]:
    deps: list[dict[str, str]] = []
    in_block = False
    for raw in content.splitlines():
        line = raw.split("//", 1)[0].strip()
        if line == "require (":
            in_block = True
            continue
        if in_block and line == ")":
            in_block = False
            continue
        if line.startswith("require "):
            line = line[len("require ") :].strip()
        m = GOMOD_REQ_RE.match(line)
        if m:
            deps.append({"name": m.group(1), "version": m.group(2), "ecosystem": "Go"})
    return deps


def parse_manifest(path: str, content: str) -> list[dict[str, str]]:
    lower = path.lower().rsplit("/", 1)[-1]
    if lower == "requirements.txt" or (lower.startswith("requirements") and lower.endswith(".txt")):
        return parse_requirements_txt(content)
    if lower == "pyproject.toml":
        return parse_pyproject_toml(content)
    if lower == "package.json":
        return parse_package_json(content)
    if lower == "go.mod":
        return parse_go_mod(content)
    return []


def _extract_severity(vuln: dict[str, Any]) -> str:
    db_spec = vuln.get("database_specific") or {}
    sev = db_spec.get("severity")
    if isinstance(sev, str) and sev.strip():
        return sev.strip().upper()
    for entry in vuln.get("severity") or []:
        if not isinstance(entry, dict):
            continue
        score = str(entry.get("score") or "")
        if "CVSS:3" in score:
            # Parse numeric if provided directly, otherwise defer
            continue
        try:
            num = float(score)
            if num >= 9.0:
                return "CRITICAL"
            if num >= 7.0:
                return "HIGH"
            if num >= 4.0:
                return "MODERATE"
            return "LOW"
        except ValueError:
            pass
    return "MODERATE"


def _extract_fixed_version(vuln: dict[str, Any], pkg_name: str, ecosystem: str) -> str | None:
    for affected in vuln.get("affected") or []:
        if not isinstance(affected, dict):
            continue
        pkg = affected.get("package") or {}
        if pkg.get("ecosystem") != ecosystem:
            continue
        if (pkg.get("name") or "").lower() != pkg_name.lower():
            continue
        for rng in affected.get("ranges") or []:
            for ev in rng.get("events") or []:
                if isinstance(ev, dict) and ev.get("fixed"):
                    return str(ev["fixed"])
    return None


class OsvClient:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        *,
        circuit_breaker: CircuitBreaker | None = None,
        timeout_tracker: ChaosTimeoutTracker | None = None,
    ) -> None:
        self.http_client = http_client
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self.timeout_tracker = timeout_tracker or ChaosTimeoutTracker()

    async def query_manifests(
        self,
        manifests: dict[str, str],
        *,
        thread_id: str = "global",
        inject_timeout: bool = False,
        on_retry_event: Callable[[int, str, int | None], Awaitable[None]] | None = None,
    ) -> tuple[dict[str, Any], int, int]:
        deps: list[dict[str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        for path, content in manifests.items():
            for dep in parse_manifest(path, content):
                key = (dep["ecosystem"], dep["name"].lower(), dep["version"])
                if key not in seen:
                    seen.add(key)
                    deps.append(dep)
        deps = deps[:MAX_QUERIES]
        if not deps:
            return {"packages_checked": 0, "advisories": [], "total_matches": 0}, 200, 0

        payload = {
            "queries": [
                {
                    "package": {"name": d["name"], "ecosystem": d["ecosystem"]},
                    "version": d["version"],
                }
                for d in deps
            ]
        }
        resp, retry_count = await request_with_retry(
            self.http_client,
            "POST",
            OSV_QUERYBATCH_URL,
            tool_name="osv_dev",
            thread_id=thread_id,
            inject_timeout=inject_timeout,
            timeout_tracker=self.timeout_tracker,
            circuit_breaker=self.circuit_breaker,
            json=payload,
            on_retry_event=on_retry_event,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"OSV.dev querybatch HTTP {resp.status_code}: {resp.text[:250]}")

        batch_results = (resp.json() or {}).get("results") or []
        matches: list[tuple[str, dict[str, str]]] = []
        seen_ids: set[str] = set()
        total_matches = 0
        for dep, result in zip(deps, batch_results, strict=False):
            vulns = (result or {}).get("vulns") or []
            total_matches += len(vulns)
            for v in vulns:
                vid = v.get("id")
                if vid and vid not in seen_ids:
                    seen_ids.add(vid)
                    matches.append((vid, dep))

        top_matches = matches[:MAX_VULN_DETAILS]
        sem = asyncio.Semaphore(5)

        async def fetch_detail(vid: str, dep: dict[str, str]) -> OsvAdvisory:
            async with sem:
                try:
                    detail_resp, _ = await request_with_retry(
                        self.http_client,
                        "GET",
                        f"{OSV_VULN_URL}/{vid}",
                        tool_name="osv_dev",
                        thread_id=thread_id,
                        circuit_breaker=self.circuit_breaker,
                        max_attempts=2,
                    )
                    if detail_resp.status_code == 200:
                        vuln = detail_resp.json()
                        summary = (vuln.get("summary") or vuln.get("details") or "Security advisory")[:200]
                        return OsvAdvisory(
                            id=vid,
                            summary=summary.strip(),
                            package=dep["name"],
                            ecosystem=dep["ecosystem"],
                            installed_version=dep["version"],
                            fixed_version=_extract_fixed_version(vuln, dep["name"], dep["ecosystem"]),
                            severity=_extract_severity(vuln),
                            osv_url=f"https://osv.dev/vulnerability/{vid}",
                        )
                except (httpx.HTTPError, ValueError, KeyError, RuntimeError) as exc:
                    logger.debug("OSV detail fetch failed for %s: %s", vid, exc)
                return OsvAdvisory(
                    id=vid,
                    summary="Advisory matched via OSV.dev querybatch",
                    package=dep["name"],
                    ecosystem=dep["ecosystem"],
                    installed_version=dep["version"],
                    fixed_version=None,
                    severity="UNKNOWN",
                    osv_url=f"https://osv.dev/vulnerability/{vid}",
                )

        advisories = await asyncio.gather(*(fetch_detail(vid, dep) for vid, dep in top_matches))
        severity_rank = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "LOW": 3, "UNKNOWN": 4}
        advisories_sorted = sorted(advisories, key=lambda a: (severity_rank.get(a.severity, 9), a.id))

        return (
            {
                "packages_checked": len(deps),
                "total_matches": total_matches,
                "advisories": [a.model_dump(mode="json") for a in advisories_sorted],
            },
            resp.status_code,
            retry_count,
        )
