"""Q20: Compose fails loudly and no usable credential is committed.

Database-free. The Compose test uses the local Docker CLI, because the only faithful way to prove a
missing required variable stops Compose is to render the real file with that variable removed.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE = REPO_ROOT / "docker-compose.yml"
CI = REPO_ROOT / ".github" / "workflows" / "ci.yml"
ENV_EXAMPLES = (REPO_ROOT / ".env.example", REPO_ROOT / "backend" / ".env.example")

FORBIDDEN_LITERALS = ("pharmacy_dev", "change-me", "dev-only-compose-key", "ci-only-key")
REQUIRED_VAR = re.compile(r"\$\{([A-Z][A-Z0-9_]*):\?")
LITERAL_DATABASE_URL = re.compile(r"postgres(?:ql)?://[^\s'\"<>]+:[^\s'\"<>@$]+@")
CI_PASSWORD = re.compile(r"ci-[a-z0-9-]+-password-2026")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def compose_required_vars() -> list[str]:
    return sorted(set(REQUIRED_VAR.findall(read(COMPOSE))))


def job_block(name: str) -> str:
    """Return the YAML text of one top-level job, including its indented children."""
    lines = read(CI).splitlines()
    start = next(index for index, line in enumerate(lines) if line == f"  {name}:")
    block = []
    for line in lines[start:]:
        if block and re.match(r"^  [a-zA-Z0-9_-]+:\s*$", line):
            break
        block.append(line)
    return "\n".join(block)


def compose_config(env: dict[str, str], env_file: str) -> subprocess.CompletedProcess:
    docker = shutil.which("docker")
    if docker is None:
        pytest.fail("docker compose is required for the Q20 fail-loudly test", pytrace=False)
    return subprocess.run(
        [docker, "compose", "--env-file", env_file, "config", "--quiet"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_q20_compose_and_ci_have_no_literal_secrets():
    for path in (COMPOSE, CI, *ENV_EXAMPLES):
        content = read(path)
        for literal in FORBIDDEN_LITERALS:
            assert literal not in content, f"old literal {literal!r} is still in {path}"
        for match in LITERAL_DATABASE_URL.finditer(content):
            pytest.fail(f"literal database URL in {path}: {match.group(0)}", pytrace=False)

    assert {"POSTGRES_PASSWORD", "DJANGO_SECRET_KEY", "DATABASE_URL"} <= set(
        compose_required_vars()
    )


def test_q20_compose_fails_when_a_required_variable_is_missing(tmp_path):
    required = compose_required_vars()
    assert required, "Compose declares no required variables"
    env = os.environ.copy()
    for name in required:
        env.pop(name, None)
    values = {name: f"test-{name.lower()}" for name in required}
    env.update(values)
    env["COMPOSE_PROJECT_NAME"] = "p4-batch0-q20"

    env_file = tmp_path / "empty.env"
    env_file.write_text("# deliberately empty: the test supplies only process environment values\n")

    ok = compose_config(env, str(env_file))
    assert ok.returncode == 0, ok.stderr

    missing = required[0]
    env.pop(missing)
    failed = compose_config(env, str(env_file))
    assert failed.returncode != 0
    assert missing in (failed.stderr + failed.stdout)


def test_q20_docker_job_sets_the_compose_variables():
    required = compose_required_vars()
    docker_job = job_block("docker")
    for name in required:
        assert name in docker_job, f"the docker job does not set {name}"

    for name in ("backend", "smoke"):
        block = job_block(name)
        assert "POSTGRES_PASSWORD" in block
        assert "DJANGO_SECRET_KEY" in block
        assert "DATABASE_URL" in block


def test_no_environment_shares_credentials():
    """The CI throwaway values are never reused by the development Compose or examples."""
    ci_values = set(CI_PASSWORD.findall(read(CI)))
    assert len(ci_values) >= 2, "expected distinct throwaway passwords for the CI roles"
    for path in (COMPOSE, *ENV_EXAMPLES):
        content = read(path)
        for value in ci_values:
            assert value not in content, f"CI credential {value!r} leaked into {path}"
