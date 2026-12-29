from __future__ import annotations

from app.schemas import PresetItem

LIVE_PRESETS: list[PresetItem] = [
    PresetItem(
        id="bug-fix-ast",
        label="Bug Fix + AST Verify",
        scenario="Real Public Bug",
        repo_url="https://github.com/pallets/itsdangerous/issues/429",
        description="URLSafeSerializer.loads silently ignores unexpected max_age argument (compact 60-file Python repo).",
        highlights=["Live GitHub issue & AST", "Minimal unified diff", "Ruff + syntax verification"],
    ),
    PresetItem(
        id="osv-supply-chain",
        label="Live OSV.dev Supply Chain",
        scenario="Live OSV Dependency Audit",
        repo_url="https://github.com/adeyosemanputra/pygoat/issues/608",
        description="Pinned requirements.txt repo returning real CVE/GHSA advisories from api.osv.dev/v1/querybatch.",
        highlights=["Live OSV.dev batch query", "Real CVE/GHSA correlation", "Fixed-in version matrix"],
    ),
    PresetItem(
        id="hitl-protected-path",
        label="Protected Path → HITL Pause",
        scenario="High-Risk HITL Policy Trigger",
        repo_url="https://github.com/psf/requests/issues/7661",
        description="HTTPDigestAuth.handle_401 KeyError targeting src/requests/auth.py to trigger deterministic PostgreSQL HITL pause.",
        highlights=["PROTECTED_PATH_TOUCH rule", "Durable PG checkpoint", "Approve / Reject & Re-plan"],
    ),
]
