"""CI safeguard: fail unless the PostgreSQL constraint tests were EXECUTED, not skipped.

Reads the JUnit XML written by ``pytest --junitxml``. The accounts database tests are skipped
unless RUN_DB_CONSTRAINT_TESTS=1, so a missing or misspelled variable would otherwise leave CI green
without verifying anything. This checks what actually ran, not what was configured.

Scope: testcases named ``test_db_*`` in ``tests/test_accounts_user.py`` (must be present, executed
and passed), plus any other test in that module skipped for the database-gate reason (always an
error, so a gated test that is not named ``test_db_*`` cannot be skipped unnoticed). It never
inspects other tests, and it does not replace pytest's own pass/fail result (this step only runs
after the pytest step succeeded, so real failures still fail the job at the pytest step).

Usage: python check_db_tests_executed.py <junit.xml>
"""

import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

TEST_MODULE = "test_accounts_user"
DB_PREFIX = "test_db_"
# Part of the skip reason of the ``db_constraints`` marker in tests/test_accounts_user.py.
# tests/test_ci_checker.py asserts that it still matches that reason.
GATE_SKIP_MARKER = "ISOLATED PostgreSQL"

# Each of these must be present AND executed. A rename or deletion fails the check loudly, so the
# list must be updated together with the tests.
REQUIRED = {
    "test_db_server_encoding_is_utf8",
    "test_db_translate_expression_matches_the_python_rule_per_code_point",
    "test_db_regex_alternative_probe_informational",
    "test_db_rejects_bad_values_on_every_bypass_write_path",
    "test_db_accepts_every_printable_ascii_character_except_uppercase",
    "test_db_case_insensitive_uniqueness_and_lookup",
    "test_db_punycode_domain_is_stored_verbatim_and_unique",
    "test_db_full_clean_reports_a_padded_case_variant_as_a_unique_violation",
}

# Parametrized tests must run exactly this many cases. Keep in sync with BAD_STORED_VALUES in
# tests/test_accounts_user.py: fewer means parameters were deselected, more means duplicates.
EXPECTED_CASES = {
    "test_db_rejects_bad_values_on_every_bypass_write_path": 10,
}


def outcome(case):
    tags = {child.tag for child in case}
    if "skipped" in tags:
        return "skipped"
    if tags & {"failure", "error"}:
        return "failed"
    return "passed"


def skipped_for_db_gate(case):
    """True if the testcase was skipped with the database-gate reason (any test name)."""
    return any(
        child.tag == "skipped" and GATE_SKIP_MARKER in (child.get("message") or "")
        for child in case
    )


def main(path):
    module_cases = [
        case
        for case in ET.parse(path).getroot().iter("testcase")
        if TEST_MODULE in (case.get("classname") or "")
    ]
    cases = [case for case in module_cases if (case.get("name") or "").startswith(DB_PREFIX)]
    by_function = defaultdict(lambda: defaultdict(int))
    for case in cases:
        function = case.get("name").split("[", 1)[0]
        by_function[function][outcome(case)] += 1

    problems = []
    for function in sorted(REQUIRED - set(by_function)):
        problems.append(f"missing: {function} (renamed or removed? update REQUIRED)")
    for function, counts in sorted(by_function.items()):
        if counts["skipped"]:
            problems.append(f"SKIPPED: {function} ({counts['skipped']} case(s))")
        if counts["failed"]:
            problems.append(f"FAILED: {function} ({counts['failed']} case(s))")

    for case in module_cases:
        name = case.get("name") or ""
        if not name.startswith(DB_PREFIX) and skipped_for_db_gate(case):
            problems.append(
                f"SKIPPED (database gate): {name} is not named {DB_PREFIX}* "
                "but was skipped for lack of PostgreSQL"
            )

    for function, expected in sorted(EXPECTED_CASES.items()):
        counts = by_function.get(function)
        if counts is None:
            continue  # already reported as missing
        total, passed = sum(counts.values()), counts["passed"]
        if total != expected or passed != expected:
            problems.append(
                f"COUNT: {function} expected exactly {expected} executed cases, "
                f"found {total} ({passed} passed)"
            )

    executed = sum(c["passed"] for c in by_function.values())
    print(f"PostgreSQL constraint tests in report: {len(cases)}; executed and passed: {executed}")
    for function, counts in sorted(by_function.items()):
        print(f"  {function}: {dict(counts)}")
    if problems:
        print("\nPostgreSQL constraint tests were NOT all executed:")
        for line in problems:
            print(f"  - {line}")
        print("Check that RUN_DB_CONSTRAINT_TESTS=1 is set on the pytest step.")
        return 1
    print("OK: every required PostgreSQL constraint test was executed.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
