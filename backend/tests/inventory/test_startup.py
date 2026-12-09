"""Start-up with the inventory API enabled through the environment (ADR-0013 H2, decisions 4, 6).

Real subprocesses: settings are read once at import, so the environment is the only honest way to
switch the API on. Nothing here connects to a database (``check`` and ``spectacular`` do not).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from .helpers import standard_snapshots, write_dataset

BACKEND_DIR = Path(__file__).resolve().parents[2]
PREFIXES = ("INVENTORY_", "FRESHNESS_", "DJANGO_DEBUG")


def run(args, env_extra=None, *, debug=False, code=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(PREFIXES)}
    env.setdefault("DJANGO_SECRET_KEY", "test-key")
    env.setdefault("DATABASE_URL", "postgres://u:p@127.0.0.1:1/none")  # never connected to
    # The D7 check refuses a per-process cache when DEBUG is false. These tests never touch the
    # cache; a database-backed cache config satisfies the check without connecting.
    env.setdefault("CACHE_URL", "dbcache://test-cache")
    env["DJANGO_DEBUG"] = "true" if debug else "false"
    env.update(env_extra or {})
    command = [sys.executable, *(["-c", code] if code else ["manage.py", *args])]
    return subprocess.run(
        command, cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=180
    )


def enabled(data_dir, **extra):
    return {
        "INVENTORY_DATA_DIR": str(data_dir),
        "INVENTORY_CHAIN_ID": "chain-01",
        "DEV_USER_CHAIN_ID": "chain-01",  # D3: must match when the inventory API is on
        **extra,
    }


def refused(result, message):
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert message in result.stderr


# ---- the API is enabled only by INVENTORY_DATA_DIR -----------------------------------------

RESOLVE = (
    "import django, sys; django.setup()\n"
    "from django.urls import Resolver404, resolve\n"
    "found = []\n"
    "for path in ('/api/v1/branches/', '/api/v1/products/', '/api/v1/inventory/snapshots/'):\n"
    "    try:\n"
    "        resolve(path); found.append(path)\n"
    "    except Resolver404:\n"
    "        pass\n"
    "print(len(found))\n"
)


def resolved(result):
    assert result.returncode == 0, result.stderr
    return int(result.stdout.strip().splitlines()[-1])


def test_without_a_data_dir_no_inventory_url_is_mounted_and_check_passes():
    assert run(["check"]).returncode == 0
    assert resolved(run([], code=RESOLVE)) == 0


def test_with_a_data_dir_the_three_urls_are_mounted_and_check_passes(fixture_dir):
    assert run(["check"], enabled(fixture_dir)).returncode == 0
    assert resolved(run([], enabled(fixture_dir), code=RESOLVE)) == 3


def test_the_enabled_api_produces_a_valid_warning_free_openapi_schema(fixture_dir, tmp_path):
    out = tmp_path / "schema.json"
    result = run(
        [
            "spectacular",
            "--fail-on-warn",
            "--validate",
            "--format",
            "openapi-json",
            "--file",
            str(out),
        ],
        enabled(fixture_dir),
    )
    assert result.returncode == 0, result.stderr
    paths = set(json.loads(out.read_text(encoding="utf-8"))["paths"])
    assert {"/api/v1/branches/", "/api/v1/products/", "/api/v1/inventory/snapshots/"} <= paths


def test_the_default_schema_without_the_api_has_no_inventory_paths(tmp_path):
    out = tmp_path / "schema.json"
    result = run(["spectacular", "--fail-on-warn", "--format", "openapi-json", "--file", str(out)])
    assert result.returncode == 0, result.stderr
    paths = set(json.loads(out.read_text(encoding="utf-8"))["paths"])
    assert not {p for p in paths if "branches" in p or "products" in p or "inventory" in p}


# ---- a wrong enabled configuration stops start-up ------------------------------------------


def test_a_missing_dev_user_chain_stops_start_up(fixture_dir):
    env = {"INVENTORY_DATA_DIR": str(fixture_dir), "INVENTORY_CHAIN_ID": "chain-01"}
    refused(run(["check"], env), "DEV_USER_CHAIN_ID is required")


def test_a_mismatched_dev_user_chain_stops_start_up(fixture_dir):
    result = run(["check"], enabled(fixture_dir, DEV_USER_CHAIN_ID="chain-02"))
    refused(result, "DEV_USER_CHAIN_ID does not match")


def test_a_missing_chain_stops_start_up(fixture_dir):
    refused(run(["check"], {"INVENTORY_DATA_DIR": str(fixture_dir)}), "INVENTORY_CHAIN_ID")


def test_an_unknown_chain_stops_start_up(fixture_dir):
    # D3 must stay consistent so the inventory dataset check is the one that fails.
    extra = enabled(fixture_dir, INVENTORY_CHAIN_ID="chain-99", DEV_USER_CHAIN_ID="chain-99")
    refused(run(["check"], extra), "chain 'chain-99' is not in chains.csv")


def test_a_missing_data_dir_stops_start_up(tmp_path):
    refused(run(["check"], enabled(tmp_path / "nowhere")), "is not a directory")


def test_a_manifest_profile_that_differs_stops_start_up(tmp_path):
    root = write_dataset(tmp_path, standard_snapshots(), profile="demo")
    # D3 must stay consistent so the manifest check is the one that fails.
    result = run(["check"], enabled(root, INVENTORY_CHAIN_ID="c1", DEV_USER_CHAIN_ID="c1"))
    refused(result, "names the profile 'demo'")


def test_demo_mode_is_rejected_when_debug_is_false(fixture_dir):
    result = run(["check"], enabled(fixture_dir, FRESHNESS_MODE="demo"), debug=False)
    refused(result, "FRESHNESS_MODE=demo is rejected when DEBUG is false")


def test_the_defective_dataset_without_demo_mode_stops_start_up(fixture_dir):
    result = run(["check"], enabled(fixture_dir, INVENTORY_DATASET="defective"), debug=True)
    refused(result, "INVENTORY_DATASET=defective is allowed only when FRESHNESS_MODE=demo")


@pytest.mark.parametrize(
    "name", ["FRESHNESS_DEMO_EVALUATION_TIME", "INVENTORY_FIXTURE_REFERENCE_TIME"]
)
@pytest.mark.parametrize("bad", ["2026-04-30T21:00:00", "garbage"])
def test_an_invalid_or_naive_demo_time_stops_start_up(fixture_dir, name, bad):
    extra = enabled(fixture_dir, FRESHNESS_MODE="demo", **{name: bad})
    refused(run(["check"], extra, debug=True), name)


def test_an_invalid_max_age_stops_start_up(fixture_dir):
    refused(
        run(["check"], enabled(fixture_dir, FRESHNESS_MAX_AGE_HOURS="0")),
        "FRESHNESS_MAX_AGE_HOURS",
    )


def test_the_defective_dataset_in_demo_mode_with_debug_starts(fixture_dir):
    extra = enabled(fixture_dir, FRESHNESS_MODE="demo", INVENTORY_DATASET="defective")
    assert run(["check"], extra, debug=True).returncode == 0


def test_demo_settings_have_no_effect_in_normal_mode_even_when_garbage(fixture_dir):
    extra = enabled(
        fixture_dir,
        FRESHNESS_DEMO_EVALUATION_TIME="garbage",
        INVENTORY_FIXTURE_REFERENCE_TIME="2026-04-30T21:00:00",
    )
    assert run(["check"], extra).returncode == 0


def test_a_startup_failure_shows_a_message_not_a_data_dump(tmp_path):
    result = run(["check"], enabled(tmp_path / "nowhere"))
    assert "Traceback" in result.stderr  # Django's own error report for ImproperlyConfigured
    assert "SECRET" not in result.stderr and "test-key" not in result.stderr
