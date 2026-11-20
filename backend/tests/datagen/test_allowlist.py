"""The generator is stdlib-only and deterministic by construction (plan sections 4.1, 4.2).

Static check: an AST allowlist, stricter than ADR-0005's: only the standard library and the
generator's own modules, no clock reads, no ``hash()``, no ``round()``, no ``float()``.
Dynamic check: import the package in a fresh interpreter with every framework blocked.
"""

import ast
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
GENERATOR_DIR = BACKEND_DIR / "apps" / "datagen" / "generator"
GENERATOR_FILES = sorted(GENERATOR_DIR.rglob("*.py"))

# Standard-library modules that reach the network, a database, other processes or the import
# machinery, plus ``time`` (the clock). ``datetime.time`` is imported from ``datetime``.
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
        "time",
        "urllib",
        "xmlrpc",
    }
)
FORBIDDEN_CALLS = frozenset({"__import__", "exec", "eval", "hash", "round", "float"})
CLOCK_METHODS = frozenset({"now", "today", "utcnow", "fromtimestamp"})


def find_violations(source: str) -> list[str]:
    problems: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 1:  # inside the generator package
                continue
            if node.level > 1:
                problems.append(f"relative import leaving the generator (level {node.level})")
                continue
            names = [node.module or ""]
        else:
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
                    problems.append(f"call to {func.id}()")
                if isinstance(func, ast.Attribute) and func.attr in CLOCK_METHODS:
                    problems.append(f"clock read: .{func.attr}()")
            continue
        for name in names:
            top = name.split(".")[0]
            if top in FORBIDDEN_STDLIB:
                problems.append(f"forbidden stdlib module: {name}")
            elif top not in sys.stdlib_module_names:
                problems.append(f"non-stdlib import: {name}")
    return problems


def test_generator_files_exist():
    names = {path.name for path in GENERATOR_FILES}
    assert names >= {"__init__.py", "config.py", "rng.py", "catalog.py", "assortment.py"}


@pytest.mark.parametrize("path", GENERATOR_FILES, ids=lambda p: p.name)
def test_generator_file_imports_only_stdlib(path):
    assert find_violations(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "source",
    [
        "import django",
        "from django.conf import settings",
        "import domain",
        "from domain.coverage import x",
        "from apps.accounts.models import User",
        "import apps",
        "import config",
        "from config import settings",
        "import numpy",
        "import requests",
        "import time",
        "import socket",
        "import importlib",
        "import subprocess",
        "x = __import__('django')",
        "from .. import apps",
        "from ..domain import coverage",
        "import datetime\nx = datetime.datetime.now()",
        "from datetime import date\nx = date.today()",
        "x = hash('a')",
        "x = round(2.5)",
        "x = float(1)",
    ],
)
def test_checker_detects_forbidden_code(source):
    assert find_violations(source), f"checker missed: {source}"


@pytest.mark.parametrize(
    "source",
    [
        "import hashlib, json, random, csv",
        "from decimal import Decimal",
        "from datetime import date, datetime, time, timedelta",
        "from zoneinfo import ZoneInfo",
        "from pathlib import Path",
        "from . import rng",
        "from .config import GeneratorConfig",
    ],
)
def test_checker_accepts_allowed_code(source):
    assert find_violations(source) == []


# Production code must not import the generator (ARCHITECTURE_PROPOSAL.md section 3). The one
# exception is the development command that runs it (plan section 4.1); nothing else may.
COMMAND_FILE = (
    BACKEND_DIR / "apps" / "datagen" / "management" / "commands" / "generate_synthetic_data.py"
)
PRODUCTION_FILES = sorted(
    path
    for root in (BACKEND_DIR / "apps", BACKEND_DIR / "domain", BACKEND_DIR / "config")
    for path in root.rglob("*.py")
    if GENERATOR_DIR not in path.parents and path != COMMAND_FILE
)


def imports_generator(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            if any(alias.name.startswith("apps.datagen") for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module.startswith("apps.datagen"):
                return True
            if module == "apps" and any(alias.name == "datagen" for alias in node.names):
                return True
    return False


def test_the_development_command_is_the_only_outside_user_of_the_generator():
    assert COMMAND_FILE.is_file()
    assert imports_generator(COMMAND_FILE.read_text(encoding="utf-8"))
    assert COMMAND_FILE not in PRODUCTION_FILES


def test_production_code_does_not_import_the_generator():
    assert PRODUCTION_FILES, "no production files found - the test would pass vacuously"
    offenders = [
        str(p.relative_to(BACKEND_DIR))
        for p in PRODUCTION_FILES
        if imports_generator(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import apps.datagen.generator", True),
        ("from apps.datagen.generator import config", True),
        ("from apps import datagen", True),
        ("from apps.accounts import models", False),
        ("import apps.accounts", False),
    ],
)
def test_generator_import_checker(source, expected):
    assert imports_generator(source) is expected


def test_import_in_fresh_interpreter_loads_no_framework():
    """Importing every generator module with the frameworks blocked loads only stdlib modules."""
    script = textwrap.dedent(
        f"""
        import sys
        sys.path.insert(0, {str(BACKEND_DIR)!r})
        for name in ["django", "rest_framework", "psycopg", "environ", "config", "domain",
                     "requests", "httpx", "numpy", "pandas"]:
            sys.modules[name] = None  # any import of these raises ImportError
        before = set(sys.modules)
        from apps.datagen.generator import assortment, catalog, config, rng, units, writers
        loaded = {{name.split(".")[0] for name in set(sys.modules) - before}}
        # Platform build data that ``zoneinfo`` -> ``sysconfig`` loads on Linux; part of the stdlib.
        extra = {{
            n for n in loaded
            if n not in sys.stdlib_module_names and not n.startswith("_sysconfigdata")
        }}
        assert extra <= {{"apps"}}, extra
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
