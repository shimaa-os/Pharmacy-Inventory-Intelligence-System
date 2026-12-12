"""Static checks of ADR-0013 decision 2: the adapter stays isolated, no model before P4."""

import ast
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
INVENTORY_DIR = BACKEND_DIR / "apps" / "inventory"


def python_files(root):
    return sorted(p for p in root.rglob("*.py") if "migrations" not in p.parts)


def imports_of(source):
    modules = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules.append(("." * node.level) + (node.module or ""))
            if node.module == "apps":
                modules += [f"apps.{alias.name}" for alias in node.names]
    return modules


def test_the_inventory_package_has_the_agreed_modules():
    names = {p.relative_to(INVENTORY_DIR).as_posix() for p in python_files(INVENTORY_DIR)}
    assert {
        "config.py",
        "repository.py",
        "runtime.py",
        "services.py",
        "api/views.py",
        "api/serializers.py",
        "api/urls.py",
        "api/errors.py",
        "api/params.py",
        "api/pagination.py",
        "api/clock.py",
    } <= names


def test_nothing_under_apps_inventory_imports_the_generator():
    files = python_files(INVENTORY_DIR)
    assert len(files) >= 10, "the check would be vacuous"
    offenders = [
        str(p.relative_to(BACKEND_DIR))
        for p in files
        if any(m.startswith("apps.datagen") for m in imports_of(p.read_text(encoding="utf-8")))
    ]
    assert offenders == []


def test_the_generator_is_still_imported_only_by_its_command_among_production_code():
    from tests.datagen.test_allowlist import COMMAND_FILE, PRODUCTION_FILES, imports_generator

    assert any(INVENTORY_DIR in p.parents for p in PRODUCTION_FILES)  # inventory is covered
    importers = [p for p in PRODUCTION_FILES if imports_generator(p.read_text(encoding="utf-8"))]
    assert importers == [] and COMMAND_FILE.is_file()


FILE_ACCESS = (
    "import csv",
    "import json",
    ".read_text(",
    ".open(",
    "open(",
    ".is_file(",
    ".is_dir(",
)


def test_only_the_repository_touches_files():
    """File reading is isolated in the adapter (ADR-0013 decision 2): P4 replaces one module."""
    touching = [
        p.relative_to(INVENTORY_DIR).as_posix()
        for p in python_files(INVENTORY_DIR)
        if any(token in p.read_text(encoding="utf-8") for token in FILE_ACCESS)
    ]
    assert touching == ["repository.py"]


def test_the_domain_reads_no_clock_and_no_setting():
    source = (BACKEND_DIR / "domain" / "freshness.py").read_text(encoding="utf-8")
    assert "now()" not in source and "settings" not in source and "datetime.utcnow" not in source


def test_no_product_or_inventory_model_and_no_migration_is_added():
    models = ast.parse((INVENTORY_DIR / "models.py").read_text(encoding="utf-8"))
    assert [n for n in ast.walk(models) if isinstance(n, ast.ClassDef)] == []
    migrations = sorted(p.name for p in (INVENTORY_DIR / "migrations").glob("*.py"))
    assert migrations == ["__init__.py"]
    # Tenancy now owns the batch 1 tables (ADR-0016), so only the still-deferred apps must be empty.
    for app in ("catalog", "forecasting"):
        assert sorted(p.name for p in (BACKEND_DIR / "apps" / app / "migrations").glob("*.py")) == [
            "__init__.py"
        ]


def test_the_batch_adds_no_dependency():
    import tomllib

    pyproject = tomllib.loads((BACKEND_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    assert [d.split(">")[0].split("[")[0] for d in pyproject["project"]["dependencies"]] == [
        "django",
        "django-environ",
        "djangorestframework",
        "drf-spectacular",
        "psycopg",
    ]
