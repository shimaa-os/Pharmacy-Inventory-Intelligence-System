"""The committed frontend OpenAPI file must match the API this backend serves (batch B test 15).

The file is the input of ``npm run gen:types``; when the contract changes, regenerate both it and
``frontend/src/api/schema.d.ts`` (see ``frontend/package.json``). This test is the backend half of
the drift gate, ``npm run check:api-types`` is the frontend half.

The inventory endpoints exist only when the API is enabled, so the test generates the pinned
fixture dataset first and points the schema run at it. That keeps the branches, products and
snapshots contract inside the gate instead of documenting only the authentication endpoints.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
FRONTEND_SCHEMA = BACKEND_DIR.parent / "frontend" / "openapi.json"
FIXTURE_SEED = "20260401"


def _clean_env() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("INVENTORY_", "FRESHNESS_", "DJANGO_DEBUG"))
    }
    env.setdefault("DJANGO_SECRET_KEY", "test-key")
    env.setdefault("DATABASE_URL", "postgres://u:p@127.0.0.1:1/none")  # never connected to
    env["DJANGO_DEBUG"] = "false"  # the schema route itself is DEBUG-only and must not appear
    # The D7 start-up check refuses a per-process cache when DEBUG is false; a database-backed
    # cache satisfies it. Only the configuration is inspected, nothing connects.
    env["CACHE_URL"] = "dbcache://schema-check"
    return env


def _run(args: list[str], env: dict[str, str]):
    return subprocess.run(
        [sys.executable, *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_the_committed_openapi_file_matches_the_live_schema(tmp_path):
    env = _clean_env()
    data_dir = tmp_path / "fixture"
    generated = _run(
        [
            "manage.py",
            "generate_synthetic_data",
            "--profile",
            "fixture",
            "--seed",
            FIXTURE_SEED,
            "--out",
            str(data_dir),
        ],
        env,
    )
    assert generated.returncode == 0, generated.stderr

    env.update(
        {
            "INVENTORY_DATA_DIR": str(data_dir),
            "INVENTORY_CHAIN_ID": "chain-01",
            "DEV_USER_CHAIN_ID": "chain-01",
        }
    )
    out = tmp_path / "openapi.json"
    result = _run(
        [
            "manage.py",
            "spectacular",
            "--fail-on-warn",
            "--validate",
            "--format",
            "openapi-json",
            "--file",
            str(out),
        ],
        env,
    )
    assert result.returncode == 0, result.stderr

    live = json.loads(out.read_text(encoding="utf-8"))
    committed = json.loads(FRONTEND_SCHEMA.read_text(encoding="utf-8"))
    assert committed == live, (
        "frontend/openapi.json is out of date. Regenerate it with "
        "`manage.py spectacular --format openapi-json --file ../frontend/openapi.json` "
        "(with the inventory API enabled) and run `npm run gen:types`."
    )
