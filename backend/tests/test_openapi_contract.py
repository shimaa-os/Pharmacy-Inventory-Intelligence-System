"""The committed frontend OpenAPI file must match the API this backend serves (batch B test 15).

The file is the input of ``npm run gen:types``; when the contract changes, regenerate both it and
``frontend/src/api/schema.d.ts`` (see ``frontend/package.json``). This test is the backend half of
the drift gate, ``npm run check:api-types`` is the frontend half.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
FRONTEND_SCHEMA = BACKEND_DIR.parent / "frontend" / "openapi.json"


def test_the_committed_openapi_file_matches_the_live_schema(tmp_path):
    out = tmp_path / "openapi.json"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("INVENTORY_", "FRESHNESS_", "DJANGO_DEBUG"))
    }
    env.setdefault("DJANGO_SECRET_KEY", "test-key")
    env.setdefault("DATABASE_URL", "postgres://u:p@127.0.0.1:1/none")  # never connected to
    env["DJANGO_DEBUG"] = "false"  # the schema route itself is DEBUG-only and must not appear
    # Pin the inventory API off even if a developer's .env enables it (environ.read_env does not
    # overwrite existing variables, and an empty value means "disabled").
    env["INVENTORY_DATA_DIR"] = ""
    # The D7 start-up check refuses a per-process cache when DEBUG is false; a database-backed
    # cache satisfies it. Only the configuration is inspected, nothing connects.
    env["CACHE_URL"] = "dbcache://schema-check"

    result = subprocess.run(
        [
            sys.executable,
            "manage.py",
            "spectacular",
            "--fail-on-warn",
            "--validate",
            "--format",
            "openapi-json",
            "--file",
            str(out),
        ],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr

    live = json.loads(out.read_text(encoding="utf-8"))
    committed = json.loads(FRONTEND_SCHEMA.read_text(encoding="utf-8"))
    assert committed == live, (
        "frontend/openapi.json is out of date. Regenerate it with "
        "`manage.py spectacular --format openapi-json --file ../frontend/openapi.json` "
        "and run `npm run gen:types`."
    )
