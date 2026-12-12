"""Batch 1 static guard: ``unscoped()`` is only called from the allow-listed middleware."""

import ast
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALLOWED_UNSCOPED_CALLERS = {"apps/tenancy/middleware.py"}


def _unscoped_callers():
    callers = set()
    for path in (BACKEND_DIR / "apps").rglob("*.py"):
        if "migrations" in path.parts:
            continue
        relative = path.relative_to(BACKEND_DIR).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "unscoped"
            ):
                callers.add(relative)
    return callers


def test_unscoped_calls_are_allow_listed():
    callers = _unscoped_callers()
    assert callers & ALLOWED_UNSCOPED_CALLERS, "the allow-list names a file with no unscoped() call"
    offenders = callers - ALLOWED_UNSCOPED_CALLERS
    assert offenders == set(), f"unscoped() outside the allow-list: {sorted(offenders)}"
