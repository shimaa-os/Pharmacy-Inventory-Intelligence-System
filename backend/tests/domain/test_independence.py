"""The domain package must stay independent of Django, DRF, databases and external APIs (ADR-0005).

Static check: an AST allowlist (stdlib + ``domain`` only). Dynamic check: import the package in a
fresh interpreter and verify that no third-party or project module was loaded.
"""

import ast
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
DOMAIN_DIR = BACKEND_DIR / "domain"
DOMAIN_FILES = sorted(DOMAIN_DIR.rglob("*.py"))

# Standard-library modules that reach the network, a database, other processes or the import
# machinery. They are in the stdlib but do not belong in a pure domain.
FORBIDDEN_STDLIB = frozenset(
    {
        "asyncio",
        "builtins",
        "ctypes",
        "ftplib",
        "http",
        "imaplib",
        "importlib",
        "multiprocessing",
        "pickle",
        "poplib",
        "runpy",
        "smtplib",
        "socket",
        "sqlite3",
        "ssl",
        "subprocess",
        "urllib",
        "xmlrpc",
    }
)
FORBIDDEN_CALLS = frozenset({"__import__", "exec", "eval"})


def find_violations(source: str) -> list[str]:
    """Return a description of every import or call that the domain is not allowed to use."""
    problems: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 1:  # ``from . import x`` / ``from .x import y``: inside the package
                continue
            if node.level > 1:  # ``from .. import x`` leaves the domain package
                problems.append(f"relative import leaving the domain package (level {node.level})")
                continue
            names = [node.module or ""]
        else:
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in FORBIDDEN_CALLS
            ):
                problems.append(f"call to {node.func.id}()")
            continue
        for name in names:
            top = name.split(".")[0]
            if top == "domain":
                continue
            if top in FORBIDDEN_STDLIB:
                problems.append(f"forbidden stdlib module: {name}")
            elif top not in sys.stdlib_module_names:
                problems.append(f"non-stdlib import: {name}")
    return problems


def test_domain_files_exist():
    assert DOMAIN_FILES, "no domain files found - the test would pass vacuously"
    names = {path.name for path in DOMAIN_FILES}
    assert names >= {"__init__.py", "freshness.py", "coverage.py", "matching.py"}


@pytest.mark.parametrize("path", DOMAIN_FILES, ids=lambda p: p.name)
def test_domain_file_imports_only_stdlib(path):
    assert find_violations(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "source",
    [
        "import django",
        "from django.db import models",
        "from django.conf import settings",
        "import rest_framework",
        "from rest_framework import serializers",
        "import psycopg",
        "import environ",
        "from apps.accounts.models import User",
        "import config",
        "import requests",
        "import numpy as np",
        "import pandas",
        "import urllib.request",
        "from urllib import request",
        "import socket",
        "import sqlite3",
        "import importlib",
        "x = __import__('django')",
        "import builtins",
        "import runpy",
        "import pickle",
        "import multiprocessing",
        "from multiprocessing import Pool",
        "from .. import apps",
        "from ..apps import x",
        "from ..apps.accounts.models import User",
        "from ... import anything",
        "def f():\n    from .. import apps",
    ],
)
def test_checker_detects_forbidden_code(source):
    assert find_violations(source), f"checker missed: {source}"


@pytest.mark.parametrize(
    "source",
    [
        "from dataclasses import dataclass",
        "import enum",
        "from datetime import date, datetime, timedelta",
        "from decimal import Decimal",
        "from collections.abc import Sequence",
        "from typing import Protocol",
        "from __future__ import annotations",
        "from . import freshness",
        "from .freshness import FreshnessStatus",
        "from domain.freshness import FreshnessStatus",
        "import domain.coverage",
    ],
)
def test_checker_accepts_allowed_code(source):
    assert find_violations(source) == []


def test_import_in_fresh_interpreter_loads_no_framework():
    """Importing the domain with every framework blocked must work and load only stdlib modules."""
    script = textwrap.dedent(
        f"""
        import sys
        sys.path.insert(0, {str(BACKEND_DIR)!r})
        blocked = ["django", "rest_framework", "psycopg", "environ", "apps", "config",
                   "requests", "httpx", "numpy", "pandas"]
        for name in blocked:
            sys.modules[name] = None  # any import of these raises ImportError
        before = set(sys.modules)
        import domain, domain.freshness, domain.coverage, domain.matching
        loaded = {{name.split(".")[0] for name in set(sys.modules) - before}}
        extra = {{n for n in loaded if n != "domain" and n not in sys.stdlib_module_names}}
        assert not extra, extra
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
