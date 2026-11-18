"""Tests for .github/scripts/check_db_tests_executed.py (the CI "tests were executed" safeguard).

Database-free: the checker only reads a JUnit XML file, which these tests build by hand.
"""

import importlib.util
import os
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pytest

CHECKER_PATH = (
    Path(__file__).resolve().parents[2] / ".github" / "scripts" / "check_db_tests_executed.py"
)
if not CHECKER_PATH.exists():
    # Outside CI (e.g. a backend-only Docker build context) the script is legitimately absent.
    # In GitHub Actions it must exist: failing here keeps these tests from being skipped silently.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        pytest.fail(f"CI checker script not found at {CHECKER_PATH}", pytrace=False)
    pytest.skip("CI checker script is not part of this checkout", allow_module_level=True)

_spec = importlib.util.spec_from_file_location("check_db_tests_executed", CHECKER_PATH)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

CLASSNAME = "tests.test_accounts_user"
GATE_REASON = "Needs an ISOLATED PostgreSQL; set RUN_DB_CONSTRAINT_TESTS=1 (never use production)."


def make_case(name, outcome="passed", message="", classname=CLASSNAME):
    attrs = f"classname={quoteattr(classname)} name={quoteattr(name)}"
    if outcome == "passed":
        return f"<testcase {attrs}/>"
    child = {
        "skipped": f'<skipped type="pytest.skip" message={quoteattr(message)}/>',
        "failed": '<failure message="boom"/>',
        "error": '<error message="setup failed"/>',
    }[outcome]
    return f"<testcase {attrs}>{child}</testcase>"


def all_required_passing():
    cases = []
    for function in sorted(checker.REQUIRED):
        count = checker.EXPECTED_CASES.get(function, 1)
        if count == 1:
            cases.append(make_case(function))
        else:
            cases += [make_case(f"{function}[case{i}]") for i in range(count)]
    return cases


def run(tmp_path, cases):
    report = tmp_path / "report.xml"
    report.write_text(
        f'<?xml version="1.0"?><testsuites><testsuite>{"".join(cases)}</testsuite></testsuites>',
        encoding="utf-8",
    )
    return checker.main(str(report))


F4_TEST = "test_db_full_clean_reports_a_padded_case_variant_as_a_unique_violation"


def test_the_f4_postgresql_test_is_required():
    assert F4_TEST in checker.REQUIRED


def test_passes_when_every_required_test_executed(tmp_path, capsys):
    assert run(tmp_path, all_required_passing()) == 0
    assert F4_TEST in capsys.readouterr().out


def test_fails_when_the_f4_test_is_missing(tmp_path, capsys):
    cases = [c for c in all_required_passing() if F4_TEST not in c]
    assert run(tmp_path, cases) == 1
    assert f"missing: {F4_TEST}" in capsys.readouterr().out


def test_fails_when_the_f4_test_is_skipped(tmp_path, capsys):
    cases = [c for c in all_required_passing() if F4_TEST not in c]
    cases.append(make_case(F4_TEST, "skipped", GATE_REASON))
    assert run(tmp_path, cases) == 1
    assert f"SKIPPED: {F4_TEST}" in capsys.readouterr().out


def test_fails_when_the_f4_test_failed(tmp_path, capsys):
    cases = [c for c in all_required_passing() if F4_TEST not in c]
    cases.append(make_case(F4_TEST, "failed"))
    assert run(tmp_path, cases) == 1
    assert f"FAILED: {F4_TEST}" in capsys.readouterr().out


def test_fails_when_the_f4_test_errored(tmp_path, capsys):
    cases = [c for c in all_required_passing() if F4_TEST not in c]
    cases.append(make_case(F4_TEST, "error"))
    assert run(tmp_path, cases) == 1
    assert f"FAILED: {F4_TEST}" in capsys.readouterr().out


def test_fails_on_a_database_gated_test_that_is_not_named_test_db(tmp_path, capsys):
    gated = make_case("test_some_future_gated_check", "skipped", GATE_REASON)
    cases = all_required_passing() + [gated]
    assert run(tmp_path, cases) == 1
    assert "SKIPPED (database gate): test_some_future_gated_check" in capsys.readouterr().out


def test_ignores_unrelated_skips_and_other_modules(tmp_path):
    cases = all_required_passing() + [
        make_case("test_unrelated_skip", "skipped", "not on this platform"),
        make_case("test_other_module_gate", "skipped", GATE_REASON, classname="tests.test_health"),
    ]
    assert run(tmp_path, cases) == 0


def test_gate_skip_marker_matches_the_real_marker_reason():
    from tests.test_accounts_user import db_constraints

    assert checker.GATE_SKIP_MARKER in db_constraints.kwargs["reason"]
