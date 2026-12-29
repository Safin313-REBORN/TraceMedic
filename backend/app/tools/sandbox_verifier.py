from __future__ import annotations

import ast
import asyncio
import difflib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from app.schemas import FileEdit, VerificationReport
from app.security.redactor import scan_secrets

HUNK_HEADER_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")
MAX_SANDBOX_FILE_BYTES = 100 * 1024


def _normalize_diff_path(raw: str) -> str:
    cleaned = raw.strip().split("\t", 1)[0].strip()
    if cleaned.startswith(("a/", "b/")):
        cleaned = cleaned[2:]
    return cleaned


def _validate_safe_rel_path(rel_path: str) -> str | None:
    """Return error message if rel_path attempts traversal, null bytes, or absolute escape."""
    if not rel_path:
        return "Empty file path in diff."
    if "\x00" in rel_path:
        return f"Null byte forbidden in path: {rel_path!r}."
    if rel_path.startswith("/") or "\\" in rel_path:
        return f"Forbidden absolute or backslash path in diff: '{rel_path}'."
    if ":" in rel_path.split("/")[0]:
        return f"Forbidden drive/scheme prefix in diff path: '{rel_path}'."
    parts = rel_path.split("/")
    if any(p in {"", ".", ".."} for p in parts):
        return f"Forbidden traversal path in diff: '{rel_path}'."
    return None


def build_unified_diff_from_edits(
    original_files: dict[str, str],
    edits: list[FileEdit],
) -> tuple[str, list[str], list[str]]:
    """Deterministically apply structured FileEdits and emit a git-apply-valid unified diff."""
    if not edits:
        return "", [], ["No structured file edits provided."]

    working: dict[str, str] = {}
    errors: list[str] = []
    touched: list[str] = []

    for idx, edit in enumerate(edits, start=1):
        rel_path = _normalize_diff_path(edit.file_path)
        path_err = _validate_safe_rel_path(rel_path)
        if path_err:
            errors.append(f"Edit {idx}: {path_err}")
            continue
        if rel_path not in original_files:
            errors.append(
                f"Edit {idx}: Target file '{rel_path}' is not in the fetched repository allowlist."
            )
            continue

        current = working.get(rel_path, original_files[rel_path])
        if edit.original_snippet not in current:
            errors.append(
                f"Edit {idx}: Exact original_snippet not found in '{rel_path}'. "
                "Copy verbatim lines from the fetched file."
            )
            continue

        updated = current.replace(edit.original_snippet, edit.replacement_snippet, 1)
        working[rel_path] = updated
        if rel_path not in touched:
            touched.append(rel_path)

    if errors:
        return "", [], errors

    chunks: list[str] = []
    for rel_path in touched:
        orig_text = original_files[rel_path]
        new_text = working[rel_path]
        if orig_text == new_text:
            continue
        # Ensure clean trailing newlines so git apply never fails on missing EOF markers.
        orig_lines = orig_text.splitlines(keepends=True)
        new_lines = new_text.splitlines(keepends=True)
        if orig_lines and not orig_lines[-1].endswith("\n"):
            orig_lines[-1] += "\n"
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines[-1] += "\n"
        diff_lines = list(
            difflib.unified_diff(
                orig_lines,
                new_lines,
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
                n=3,
            )
        )
        if diff_lines:
            chunks.append("".join(diff_lines))

    unified = "\n".join(chunks)
    if not unified.strip():
        return "", [], ["Structured edits produced no effective diff changes."]
    return unified, touched, []


def apply_unified_diff(original_files: dict[str, str], unified_diff: str) -> tuple[dict[str, str], list[str]]:
    """Pure-Python strict unified diff applier that never touches the host repo."""
    if not unified_diff or not unified_diff.strip():
        return {}, ["Unified diff is empty."]

    for key in original_files:
        key_err = _validate_safe_rel_path(key)
        if key_err:
            return {}, [f"Allowlist path rejected: {key_err}"]

    lines = unified_diff.splitlines()
    patched_files: dict[str, str] = {}
    errors: list[str] = []

    i = 0
    found_any_file = False
    while i < len(lines):
        line = lines[i]
        if not line.startswith("--- "):
            i += 1
            continue

        old_path_raw = line[4:]
        if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
            errors.append(f"Malformed diff header near line {i + 1}: missing '+++' line.")
            break
        new_path_raw = lines[i + 1][4:]
        old_rel = _normalize_diff_path(old_path_raw)
        new_rel = _normalize_diff_path(new_path_raw)
        i += 2
        found_any_file = True

        # Reject traversal or null bytes in BOTH header lines.
        if old_rel != "/dev/null":
            err = _validate_safe_rel_path(old_rel)
            if err:
                return {}, [err]
        if new_rel != "/dev/null":
            err = _validate_safe_rel_path(new_rel)
            if err:
                return {}, [err]
        if old_rel != "/dev/null" and new_rel != "/dev/null" and old_rel != new_rel:
            return {}, [f"Cross-file rename diff rejected: '{old_rel}' -> '{new_rel}'."]

        rel_path = new_rel if new_rel != "/dev/null" else old_rel
        if rel_path not in original_files:
            return {}, [f"Target file '{rel_path}' is not in the fetched repository file allowlist."]

        orig_text = original_files[rel_path]
        orig_lines = orig_text.splitlines()
        trailing_newline = orig_text.endswith("\n")

        hunks: list[tuple[int, int, list[str]]] = []
        while i < len(lines) and not lines[i].startswith(("--- ", "diff --git ")):
            if lines[i].startswith("@@"):
                m = HUNK_HEADER_RE.match(lines[i])
                if not m:
                    return {}, [f"Malformed hunk header for '{rel_path}': {lines[i]}"]
                old_start = int(m.group(1))
                old_count = int(m.group(2)) if m.group(2) is not None else 1
                i += 1
                hunk_lines: list[str] = []
                while i < len(lines):
                    hl = lines[i]
                    if hl.startswith(("@@", "--- ", "diff --git ")):
                        break
                    if hl.startswith("\\ No newline"):
                        i += 1
                        continue
                    if hl.startswith((" ", "+", "-")):
                        hunk_lines.append(hl)
                    elif hl == "":
                        hunk_lines.append(" ")
                    else:
                        break
                    i += 1
                hunks.append((old_start, old_count, hunk_lines))
            else:
                i += 1

        if not hunks:
            return {}, [f"No hunks found for file '{rel_path}'."]

        out_lines: list[str] = []
        cursor = 0
        for old_start, _old_count, hunk_lines in hunks:
            target_idx = max(0, old_start - 1)
            if target_idx < cursor or target_idx > len(orig_lines):
                return {}, [
                    f"Hunk start line {old_start} out of bounds for '{rel_path}' ({len(orig_lines)} lines)."
                ]
            out_lines.extend(orig_lines[cursor:target_idx])
            cursor = target_idx

            for hl in hunk_lines:
                tag = hl[0]
                body = hl[1:]
                if tag == " ":
                    if cursor >= len(orig_lines) or orig_lines[cursor] != body:
                        actual = orig_lines[cursor] if cursor < len(orig_lines) else "<EOF>"
                        return {}, [
                            (
                                f"Context mismatch in '{rel_path}' at line {cursor + 1}: "
                                f"expected {body!r}, found {actual!r}."
                            )
                        ]
                    out_lines.append(orig_lines[cursor])
                    cursor += 1
                elif tag == "-":
                    if cursor >= len(orig_lines) or orig_lines[cursor] != body:
                        actual = orig_lines[cursor] if cursor < len(orig_lines) else "<EOF>"
                        return {}, [
                            (
                                f"Removal mismatch in '{rel_path}' at line {cursor + 1}: "
                                f"expected {body!r}, found {actual!r}."
                            )
                        ]
                    cursor += 1
                elif tag == "+":
                    out_lines.append(body)

        out_lines.extend(orig_lines[cursor:])
        result_text = "\n".join(out_lines) + ("\n" if trailing_newline or out_lines else "")
        patched_files[rel_path] = result_text

    if not found_any_file:
        errors.append("No valid unified diff file headers ('---' / '+++') found.")
        return {}, errors

    return patched_files, errors


async def _run_ruff(file_path: Path) -> tuple[bool, list[dict[str, Any]], str]:
    ruff_bin = shutil.which("ruff")
    if not ruff_bin:
        return True, [], ""
    try:
        proc = await asyncio.create_subprocess_exec(
            ruff_bin,
            "check",
            "--isolated",
            "--select=E,F",
            "--ignore=E501",
            "--output-format=json",
            str(file_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5.0)
    except TimeoutError:
        return False, [], "ruff check timed out after 5s."
    except OSError as exc:
        return False, [], f"ruff execution error: {exc}"

    diagnostics: list[dict[str, Any]] = []
    if stdout:
        try:
            raw_diags = json.loads(stdout.decode("utf-8", errors="replace"))
            if isinstance(raw_diags, list):
                diagnostics = [
                    {
                        "code": d.get("code"),
                        "message": d.get("message"),
                        "line": (d.get("location") or {}).get("row"),
                        "column": (d.get("location") or {}).get("column"),
                    }
                    for d in raw_diags
                ]
        except json.JSONDecodeError:
            pass

    if proc.returncode == 0:
        return True, [], ""
    err_text = stderr.decode("utf-8", errors="replace").strip()
    if diagnostics:
        lines = [
            f"{d.get('code')}: {d.get('message')} (line {d.get('line')})"
            for d in diagnostics[:10]
        ]
        err_text = "\n".join(lines)
    return False, diagnostics, err_text or f"ruff exited with code {proc.returncode}"


async def verify_unified_diff_in_sandbox(
    *,
    original_files: dict[str, str],
    unified_diff: str,
    attempt: int = 1,
) -> VerificationReport:
    """Apply diff inside strict tempdir jail and run deterministic AST, lint, and secret checks."""
    errors: list[str] = []
    ruff_diags: list[dict[str, Any]] = []

    secret_hits = scan_secrets(unified_diff)
    secret_scan_ok = not secret_hits
    if not secret_scan_ok:
        errors.append(f"Secret scan blocked patterns: {', '.join(secret_hits)}")

    for path, content in original_files.items():
        if len(content.encode("utf-8")) > MAX_SANDBOX_FILE_BYTES:
            errors.append(
                f"File '{path}' exceeds sandbox size limit ({MAX_SANDBOX_FILE_BYTES} bytes)."
            )
            return VerificationReport(
                attempt=attempt,
                passed=False,
                ast_ok=False,
                lint_ok=False,
                secret_scan_ok=secret_scan_ok,
                diff_apply_ok=False,
                errors=errors,
                ruff_diagnostics=[],
                stderr="\n".join(errors),
            )

    patched_files, apply_errors = apply_unified_diff(original_files, unified_diff)
    diff_apply_ok = not apply_errors
    if not diff_apply_ok:
        errors.extend(apply_errors)
        return VerificationReport(
            attempt=attempt,
            passed=False,
            ast_ok=False,
            lint_ok=False,
            secret_scan_ok=secret_scan_ok,
            diff_apply_ok=False,
            errors=errors,
            ruff_diagnostics=[],
            stderr="\n".join(errors),
        )

    for rel_path, content in patched_files.items():
        if len(content.encode("utf-8")) > MAX_SANDBOX_FILE_BYTES:
            errors.append(
                f"Patched file '{rel_path}' exceeds sandbox size limit ({MAX_SANDBOX_FILE_BYTES} bytes)."
            )
            return VerificationReport(
                attempt=attempt,
                passed=False,
                ast_ok=False,
                lint_ok=False,
                secret_scan_ok=secret_scan_ok,
                diff_apply_ok=False,
                errors=errors,
                ruff_diagnostics=[],
                stderr="\n".join(errors),
            )

    ast_ok = True
    lint_ok = True

    with tempfile.TemporaryDirectory(prefix="tracemedic_sandbox_") as tmpdir:
        tmp_root = Path(tmpdir).resolve()
        for rel_path, content in patched_files.items():
            candidate = tmp_root / rel_path
            # Reject symlinks anywhere along the path before writing.
            cursor = tmp_root
            for part in Path(rel_path).parts:
                cursor = cursor / part
                if cursor.is_symlink():
                    errors.append(f"Symlink target rejected in sandbox: '{rel_path}'.")
                    return VerificationReport(
                        attempt=attempt,
                        passed=False,
                        ast_ok=False,
                        lint_ok=False,
                        secret_scan_ok=secret_scan_ok,
                        diff_apply_ok=False,
                        errors=errors,
                        ruff_diagnostics=[],
                        stderr="\n".join(errors),
                    )

            dest = candidate.resolve()
            if not dest.is_relative_to(tmp_root):
                errors.append(f"Path escaped sandbox directory jail: '{rel_path}'.")
                return VerificationReport(
                    attempt=attempt,
                    passed=False,
                    ast_ok=False,
                    lint_ok=False,
                    secret_scan_ok=secret_scan_ok,
                    diff_apply_ok=False,
                    errors=errors,
                    ruff_diagnostics=[],
                    stderr="\n".join(errors),
                )

            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

            suffix = dest.suffix.lower()
            if suffix == ".py":
                try:
                    ast.parse(content, filename=rel_path)
                except SyntaxError as exc:
                    ast_ok = False
                    errors.append(
                        f"AST SyntaxError in {rel_path}:{exc.lineno}:{exc.offset}: {exc.msg}"
                    )
                    continue

                file_lint_ok, file_diags, lint_err = await _run_ruff(dest)
                if not file_lint_ok:
                    lint_ok = False
                    ruff_diags.extend(file_diags)
                    errors.append(f"Ruff lint failure in {rel_path}:\n{lint_err}")
            elif suffix == ".json":
                try:
                    json.loads(content)
                except json.JSONDecodeError as exc:
                    ast_ok = False
                    errors.append(f"Invalid JSON in {rel_path}: {exc}")
            elif suffix in {".yml", ".yaml"}:
                try:
                    yaml.safe_load(content)
                except yaml.YAMLError as exc:
                    ast_ok = False
                    errors.append(f"Invalid YAML in {rel_path}: {exc}")

    passed = diff_apply_ok and ast_ok and lint_ok and secret_scan_ok
    return VerificationReport(
        attempt=attempt,
        passed=passed,
        ast_ok=ast_ok,
        lint_ok=lint_ok,
        secret_scan_ok=secret_scan_ok,
        diff_apply_ok=diff_apply_ok,
        errors=errors,
        ruff_diagnostics=ruff_diags,
        stderr="\n\n".join(errors),
    )
