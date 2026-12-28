from __future__ import annotations

from typing import Any

from app.agents.llm_router import (
    Chaos429Tracker,
    LLMCallOutcome,
    ModelOverrideFn,
    run_agent_with_fallback,
)
from app.schemas import CandidatePatch, IncidentBrief, OsvAdvisory

PATCH_SYSTEM_PROMPT = """You are TraceMedic's Patch Architect (Node 04).
Propose a minimal, clean fix targeting ONLY the real fetched repository files provided below.

Strict rules:
- Prefer returning structured `edits`: each entry specifies `file_path` (exact fetched path), `original_snippet` (verbatim exact multi-line text copied from that file, without line numbers), and `replacement_snippet` (the corrected replacement text). The backend deterministically builds a git-apply-valid unified diff via difflib.
- Never include line-number prefixes (like `  12 | `) inside snippets.
- Keep changes minimal (prefer <= 40 changed lines unless unavoidable).
- Never include secrets, API keys, tokens, or unrelated refactors.
- If previous verification stderr or human feedback is provided, fix EVERY reported error directly.
- Provide clear rollback_steps."""


def _number_lines(content: str, max_lines: int = 260) -> str:
    lines = content.splitlines()
    shown = lines[:max_lines]
    formatted = "\n".join(f"{idx + 1:4d} | {line}" for idx, line in enumerate(shown))
    if len(lines) > max_lines:
        formatted += f"\n... ({len(lines) - max_lines} more lines truncated)"
    return formatted


async def run_patch_agent(
    *,
    incident_brief: IncidentBrief,
    fetched_files: dict[str, str],
    osv_advisories: list[OsvAdvisory],
    verification_errors: list[str] | None,
    human_feedback: str | None,
    primary_model: str,
    fallback_model: str,
    thread_id: str,
    inject_429: bool = False,
    chaos_tracker: Chaos429Tracker | None = None,
    tokens_used_so_far: int = 0,
    max_run_tokens: int = 60000,
    on_warning_event: Any = None,
    model_override: ModelOverrideFn | None = None,
) -> LLMCallOutcome:
    files_section = "\n\n".join(
        f"=== FILE: {path} ===\n{_number_lines(content)}"
        for path, content in fetched_files.items()
    )
    osv_section = "\n".join(
        f"- [{a.severity}] {a.id}: {a.package}=={a.installed_version} ({a.ecosystem}) "
        f"fixed_in={a.fixed_version or 'unspecified'} | {a.summary}"
        for a in osv_advisories[:10]
    ) or "None"

    feedback_parts: list[str] = []
    if verification_errors:
        feedback_parts.append(
            "PREVIOUS VERIFICATION ERRORS (must fix all):\n" + "\n".join(verification_errors)
        )
    if human_feedback:
        feedback_parts.append(f"HUMAN REVIEWER FEEDBACK (must address):\n{human_feedback}")

    user_prompt = (
        f"Incident Brief:\n{incident_brief.model_dump_json(indent=2)}\n\n"
        f"Live OSV.dev Advisories:\n{osv_section}\n\n"
        + ("\n\n".join(feedback_parts) + "\n\n" if feedback_parts else "")
        + f"Real Fetched Repository Files:\n{files_section or '(no source files fetched)'}\n"
    )
    return await run_agent_with_fallback(
        output_type=CandidatePatch,
        system_prompt=PATCH_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        primary_model=primary_model,
        fallback_model=fallback_model,
        thread_id=thread_id,
        node_name="patch_architect",
        inject_429=inject_429,
        chaos_tracker=chaos_tracker,
        tokens_used_so_far=tokens_used_so_far,
        max_run_tokens=max_run_tokens,
        on_warning_event=on_warning_event,
        model_override=model_override,
    )
