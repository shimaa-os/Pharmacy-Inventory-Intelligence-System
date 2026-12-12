"""CI safeguard: fail unless the database-gated tests were EXECUTED, not skipped.

Reads the JUnit XML written by ``pytest --junitxml``. Database tests are skipped unless
RUN_DB_CONSTRAINT_TESTS=1, so a missing or misspelled variable would otherwise leave CI green
without verifying anything. This checks what actually ran, not what was configured.

The required list is **phase-aware**: every completed batch appends its executed database tests to
``PHASES``. ``required_tests()`` requires the union of all completed phases, so a later batch cannot
silently drop an earlier batch's evidence. A rename or deletion must update the phase entry.

Scope: testcases in the required test modules (accounts plus the P4 batch modules). Executed
evidence is checked for the required functions and the accounts ``test_db_*`` convention; any test
in those modules skipped for the database-gate reason is always an error. It never inspects
unrelated tests, and it does not replace pytest's own pass/fail result (this step only runs after
the pytest step succeeded, so real failures still fail the job at the pytest step).

Usage: python check_db_tests_executed.py <junit.xml>
"""

import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

# Part of the skip reason of the ``db_constraints`` marker in tests/test_accounts_user.py and the
# ``requires_db`` marker in the P4 tests. tests/test_ci_checker.py asserts that it still matches.
GATE_SKIP_MARKER = "ISOLATED PostgreSQL"
DB_PREFIX = "test_db_"
ACCOUNTS_MODULE = "test_accounts_user"

PHASES = {
    "accounts": {
        "modules": ("test_accounts_user",),
        "required": {
            "test_db_server_encoding_is_utf8",
            "test_db_translate_expression_matches_the_python_rule_per_code_point",
            "test_db_regex_alternative_probe_informational",
            "test_db_rejects_bad_values_on_every_bypass_write_path",
            "test_db_accepts_every_printable_ascii_character_except_uppercase",
            "test_db_case_insensitive_uniqueness_and_lookup",
            "test_db_punycode_domain_is_stored_verbatim_and_unique",
            "test_db_full_clean_reports_a_padded_case_variant_as_a_unique_violation",
        },
    },
    "p4-batch-0": {
        "modules": ("test_p4_batch0_db", "test_p4_batch0_middleware"),
        "required": {
            "test_app_role_is_not_table_owner_and_cannot_bypass_rls",
            "test_two_database_urls_are_distinct_and_admin_is_not_runtime",
            "test_app_grants_match_the_declared_allow_list",
            "test_provisioning_is_idempotent",
            "test_request_transaction_wraps_the_view",
            "test_connection_reuse_does_not_leak_the_probe",
            "test_set_local_outside_atomic_is_a_noop",
        },
    },
    "p4-batch-1": {
        "modules": (
            "test_p4_batch1_models",
            "test_p4_batch1_middleware",
            "test_p4_batch1_rls",
            "test_p4_batch1_audit",
            "test_p4_batch1_admin",
            "test_p4_batch1_static",
        ),
        "required": {
            "test_tenant_models_declare_uuid_primary_keys",
            "test_membership_resolution_before_chain_context",
            "test_connection_reuse_does_not_leak_chain",
            "test_staff_without_membership_gets_no_tenant_data",
            "test_rls_returns_zero_rows_without_chain_setting",
            "test_every_tenant_table_has_enable_and_force_rls",
            "test_rls_hides_other_chain",
            "test_rls_insert_update_delete_with_check",
            "test_membership_self_policy_is_select_only",
            "test_audit_insert_is_least_privilege",
            "test_audit_select_is_limited_to_chain_admin",
            "test_audit_unknown_action_rejected",
            "test_admin_registry_has_only_chain_no_user_group_no_tenant_models",
            "test_admin_is_not_mounted_outside_debug",
            "test_platform_admin_can_list_chains_through_the_admin_path",
            "test_unscoped_calls_are_allow_listed",
        },
    },
}

# Parametrized tests must run exactly this many cases. Keep in sync with the parametrization:
# fewer means parameters were deselected, more means duplicates.
EXPECTED_CASES = {
    "test_db_rejects_bad_values_on_every_bypass_write_path": 10,
    "test_rls_insert_update_delete_with_check": 4,
}


def required_tests():
    return set().union(*(phase["required"] for phase in PHASES.values()))


def required_modules():
    return tuple(module for phase in PHASES.values() for module in phase["modules"])


REQUIRED = required_tests()
MODULES = required_modules()


def outcome(case):
    tags = {child.tag for child in case}
    if "skipped" in tags:
        return "skipped"
    if tags & {"failure", "error"}:
        return "failed"
    return "passed"


def skipped_for_db_gate(case):
    """True if the testcase was skipped with the database-gate reason."""
    return any(
        child.tag == "skipped" and GATE_SKIP_MARKER in (child.get("message") or "")
        for child in case
    )


def is_checked_case(case):
    """Required by name, or the accounts module's historical ``test_db_*`` naming convention."""
    function = (case.get("name") or "").split("[", 1)[0]
    if function in REQUIRED:
        return True
    classname = case.get("classname") or ""
    return ACCOUNTS_MODULE in classname and function.startswith(DB_PREFIX)


def main(path):
    cases = [
        case
        for case in ET.parse(path).getroot().iter("testcase")
        if any(module in (case.get("classname") or "") for module in MODULES)
    ]
    checked = [case for case in cases if is_checked_case(case)]
    by_function = defaultdict(lambda: defaultdict(int))
    for case in checked:
        function = (case.get("name") or "").split("[", 1)[0]
        by_function[function][outcome(case)] += 1

    problems = []
    for function in sorted(REQUIRED - set(by_function)):
        problems.append(f"missing: {function} (renamed or removed? update PHASES)")
    for function, counts in sorted(by_function.items()):
        if counts["skipped"]:
            problems.append(f"SKIPPED: {function} ({counts['skipped']} case(s))")
        if counts["failed"]:
            problems.append(f"FAILED: {function} ({counts['failed']} case(s))")

    for case in cases:
        if skipped_for_db_gate(case):
            problems.append(
                f"SKIPPED (database gate): {case.get('name')} was skipped for lack of PostgreSQL"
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
    print(
        f"Database-gated tests in report: {len(checked)}; executed and passed: {executed} "
        f"(phases: {', '.join(sorted(PHASES))})"
    )
    for function, counts in sorted(by_function.items()):
        print(f"  {function}: {dict(counts)}")
    if problems:
        print("\nDatabase-gated tests were NOT all executed:")
        for line in problems:
            print(f"  - {line}")
        print("Check that RUN_DB_CONSTRAINT_TESTS=1 is set on the pytest step.")
        return 1
    print("OK: every required database-gated test was executed.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
