from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path

import pytest

from app.schemas import FileEdit
from app.tools.sandbox_verifier import build_unified_diff_from_edits, verify_unified_diff_in_sandbox


@pytest.mark.asyncio
async def test_sandbox_passes_valid_minimal_python_diff() -> None:
    original = {
        "src/parser.py": (
            "def parse_header(raw: str) -> str:\n"
            '    return raw.split(":")[1]\n'
        )
    }
    diff = (
        "--- a/src/parser.py\n"
        "+++ b/src/parser.py\n"
        "@@ -1,2 +1,5 @@\n"
        " def parse_header(raw: str) -> str:\n"
        '-    return raw.split(":")[1]\n'
        '+    parts = raw.split(":", 1)\n'
        "+    if len(parts) != 2:\n"
        '+        raise ValueError("Malformed header")\n'
        "+    return parts[1].strip()\n"
    )
    report = await verify_unified_diff_in_sandbox(original_files=original, unified_diff=diff, attempt=1)
    assert report.passed is True
    assert report.diff_apply_ok is True
    assert report.ast_ok is True
    assert report.lint_ok is True
    assert report.secret_scan_ok is True
    assert report.errors == []


@pytest.mark.asyncio
async def test_sandbox_fails_invalid_python_syntax() -> None:
    original = {"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}
    bad_diff = (
        "--- a/src/calc.py\n"
        "+++ b/src/calc.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def add(a: int, b: int) -> int:\n"
        "-    return a + b\n"
        "+    return (a + b\n"
    )
    report = await verify_unified_diff_in_sandbox(original_files=original, unified_diff=bad_diff, attempt=1)
    assert report.passed is False
    assert report.diff_apply_ok is True
    assert report.ast_ok is False
    assert "AST SyntaxError" in report.stderr


@pytest.mark.asyncio
async def test_sandbox_fails_ruff_lint_violation() -> None:
    original = {"src/app.py": "def greet() -> str:\n    return 'hi'\n"}
    lint_diff = (
        "--- a/src/app.py\n"
        "+++ b/src/app.py\n"
        "@@ -1,2 +1,4 @@\n"
        "+import os\n"
        "+\n"
        " def greet() -> str:\n"
        "     return 'hi'\n"
    )
    report = await verify_unified_diff_in_sandbox(original_files=original, unified_diff=lint_diff, attempt=1)
    assert report.passed is False
    assert report.ast_ok is True
    assert report.lint_ok is False
    assert any(d.get("code") == "F401" for d in report.ruff_diagnostics)


@pytest.mark.asyncio
async def test_sandbox_blocks_path_traversal_and_context_mismatch() -> None:
    original = {"src/a.py": "x = 1\n"}
    traversal = (
        "--- a/../etc/passwd\n"
        "+++ b/../etc/passwd\n"
        "@@ -1,1 +1,1 @@\n"
        "-x = 1\n"
        "+x = 2\n"
    )
    report1 = await verify_unified_diff_in_sandbox(original_files=original, unified_diff=traversal)
    assert report1.passed is False
    assert report1.diff_apply_ok is False
    assert "Forbidden traversal path" in report1.stderr

    mismatch = (
        "--- a/src/a.py\n"
        "+++ b/src/a.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-x = 999\n"
        "+x = 2\n"
    )
    report2 = await verify_unified_diff_in_sandbox(original_files=original, unified_diff=mismatch)
    assert report2.passed is False
    assert report2.diff_apply_ok is False
    assert "mismatch" in report2.stderr.lower()


@pytest.mark.asyncio
async def test_sandbox_rejects_oversized_file_over_100kb() -> None:
    huge = {"src/big.py": "x = 1\n" * 20000}  # ~120 KB
    diff = (
        "--- a/src/big.py\n"
        "+++ b/src/big.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-x = 1\n"
        "+x = 2\n"
    )
    report = await verify_unified_diff_in_sandbox(original_files=huge, unified_diff=diff)
    assert report.passed is False
    assert report.diff_apply_ok is False
    assert "size limit" in report.stderr.lower()


@pytest.mark.asyncio
async def test_difflib_structured_edits_pass_sandbox_and_real_git_apply() -> None:
    original = {
        "src/header.py": (
            "def parse_header(raw: str) -> str:\n"
            '    return raw.split(":")[1]\n'
        )
    }
    edits = [
        FileEdit(
            file_path="src/header.py",
            original_snippet='    return raw.split(":")[1]',
            replacement_snippet=(
                '    parts = raw.split(":", 1)\n'
                "    if len(parts) != 2:\n"
                '        raise ValueError("Malformed header")\n'
                "    return parts[1].strip()"
            ),
        )
    ]
    diff, touched, errs = build_unified_diff_from_edits(original, edits)
    assert errs == []
    assert touched == ["src/header.py"]
    assert "--- a/src/header.py" in diff
    assert "+++ b/src/header.py" in diff

    report = await verify_unified_diff_in_sandbox(original_files=original, unified_diff=diff)
    assert report.passed is True

    git_bin = shutil.which("git")
    assert git_bin is not None
    with tempfile.TemporaryDirectory(prefix="tm_git_apply_") as d:
        root = Path(d)
        target = root / "src" / "header.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(original["src/header.py"], encoding="utf-8")
        patch_file = root / "patch.diff"
        patch_file.write_text(diff, encoding="utf-8")
        proc = await asyncio.create_subprocess_exec(
            git_bin,
            "apply",
            "--check",
            str(patch_file),
            cwd=root,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=5.0)
        assert proc.returncode == 0, stderr.decode("utf-8", errors="replace")

    # Reject snippet mismatch and unfetched allowlist paths
    bad_diff, _, bad_errs = build_unified_diff_from_edits(
        original,
        [FileEdit(file_path="src/other.py", original_snippet="x", replacement_snippet="y")],
    )
    assert bad_diff == ""
    assert bad_errs
