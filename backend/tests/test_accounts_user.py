"""Tests for accounts.User (see docs/design/ACCOUNTS_USER.md).

Two groups:

* DB-free tests: run everywhere, never open a database connection.
* DB-backed tests (``db_constraints``): SKIPPED unless ``RUN_DB_CONSTRAINT_TESTS=1``. They must be
  run against an ISOLATED PostgreSQL only (never production): pytest-django creates and drops a
  ``test_<name>`` database. Until they have been executed, the database-level guarantees are
  declared but NOT verified.
"""

import os

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.base_user import AbstractBaseUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, models, transaction
from django.db.models.functions import Lower
from django.db.models.lookups import Exact

from apps.accounts.models import (
    EMAIL_MAX_LENGTH,
    PRINTABLE_ASCII,
    User,
    UserManager,
    normalize_email,
    prepare_email,
    validate_email_characters,
)

TENANT_FIELD_NAMES = {"chain", "chain_id", "branch", "branch_id", "tenant", "tenant_id", "role"}

RUN_DB_TESTS = os.environ.get("RUN_DB_CONSTRAINT_TESTS") == "1"
db_constraints = pytest.mark.skipif(
    not RUN_DB_TESTS,
    reason="Needs an ISOLATED PostgreSQL; set RUN_DB_CONSTRAINT_TESTS=1 (never use production).",
)

# Code points probed against the Python validator (and, in DB tests, against the SQL expression).
PROBE_CODE_POINTS = [*range(0x01, 0x300), 0x2028, 0x200B, 0xFEFF, 0xFF21, 0x1F600]


@pytest.fixture
def no_db_save(monkeypatch):
    """Make any call that would reach the database layer fail the test."""

    def must_not_reach_db(self, *args, **kwargs):
        pytest.fail("save() reached the DB layer")

    monkeypatch.setattr(AbstractBaseUser, "save", must_not_reach_db)


# ---------------------------------------------------------------------------------------------
# Model basics
# ---------------------------------------------------------------------------------------------


def test_auth_user_model_setting_and_resolution():
    assert settings.AUTH_USER_MODEL == "accounts.User"
    assert get_user_model() is User


def test_email_is_the_username_field_and_nothing_else_required():
    assert User.USERNAME_FIELD == "email"
    assert User.REQUIRED_FIELDS == []


def test_primary_key_is_bigint_autofield():
    pk = User._meta.pk
    assert isinstance(pk, models.BigAutoField)
    assert pk.name == "id"


def test_email_field_definition():
    field = User._meta.get_field("email")
    assert field.max_length == 254
    assert field.unique is True  # required by Django's auth.E003 check


def test_user_has_no_tenant_fields():
    names = {f.name for f in User._meta.get_fields()}
    assert not (names & TENANT_FIELD_NAMES)


# ---------------------------------------------------------------------------------------------
# Declared database constraints (enforcement itself needs PostgreSQL: see DB-backed tests)
# ---------------------------------------------------------------------------------------------


def test_exactly_the_expected_constraints_exist():
    assert {c.name for c in User._meta.constraints} == {
        "accounts_user_email_ci_unique",
        "accounts_user_email_not_empty",
        "accounts_user_email_is_lowercase",
        "accounts_user_email_printable_ascii",
    }


def test_case_insensitive_unique_constraint_is_declared():
    constraint = {c.name: c for c in User._meta.constraints}["accounts_user_email_ci_unique"]
    assert isinstance(constraint, models.UniqueConstraint)
    assert len(constraint.expressions) == 1
    assert isinstance(constraint.expressions[0], Lower)
    assert constraint.expressions[0].source_expressions[0].name == "email"


def test_not_empty_and_lowercase_check_constraints_are_declared():
    constraints = {c.name: c for c in User._meta.constraints}
    not_empty = constraints["accounts_user_email_not_empty"]
    lowercase = constraints["accounts_user_email_is_lowercase"]
    assert isinstance(not_empty, models.CheckConstraint)
    assert not_empty.condition == ~models.Q(email="")
    assert isinstance(lowercase, models.CheckConstraint)
    assert lowercase.condition == models.Q(email=Lower("email"))


def test_printable_ascii_check_constraint_uses_translate_not_regex():
    constraint = {c.name: c for c in User._meta.constraints}["accounts_user_email_printable_ascii"]
    assert isinstance(constraint, models.CheckConstraint)
    assert isinstance(constraint.condition, models.Q)
    (exact,) = constraint.condition.children
    assert isinstance(exact, Exact)
    translate = exact.lhs
    assert isinstance(translate, models.Func)
    assert translate.extra["function"] == "TRANSLATE"
    email_ref, allowed, replacement = translate.source_expressions
    assert isinstance(email_ref, models.F)
    assert email_ref.name == "email"
    assert allowed.value == PRINTABLE_ASCII
    assert replacement.value == ""
    assert exact.rhs.value == ""


def test_printable_ascii_constant():
    assert len(PRINTABLE_ASCII) == 94
    assert [ord(c) for c in PRINTABLE_ASCII] == list(range(0x21, 0x7F))
    assert " " not in PRINTABLE_ASCII


# ---------------------------------------------------------------------------------------------
# Normalization: NFKC -> strip -> lower -> NFKC (then ASCII validation as a separate step)
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Ali@X.com", "ali@x.com"),
        ("  USER@Example.COM ", "user@example.com"),
        ("already@lower.com", "already@lower.com"),
        ("ＡＢ@X.com", "ab@x.com"),  # fullwidth letters fold to ASCII
        ("ＡＢ＠Ｘ．ｃｏｍ", "ab@x.com"),  # fullwidth '@' and '.' too
        ("\u212a@x.com", "k@x.com"),  # Kelvin sign -> 'K' -> 'k'
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_email(raw, expected):
    assert normalize_email(raw) == expected
    assert UserManager.normalize_email(raw) == expected


IDEMPOTENCE_SAMPLES = ["ＡＢ@X.com", "  Mixed@Case.COM ", "ℂ@Ｘ.com", "İ@x.com", "plain@x.com"]


@pytest.mark.parametrize("raw", IDEMPOTENCE_SAMPLES)
def test_normalize_email_is_idempotent(raw):
    once = normalize_email(raw)
    assert normalize_email(once) == once


# ---------------------------------------------------------------------------------------------
# ASCII policy
# ---------------------------------------------------------------------------------------------


def test_validator_accepts_exactly_the_printable_ascii_set():
    """The Python rule must match the SQL constraint's character set for every probed code point."""
    mismatches = []
    for code in PROBE_CODE_POINTS:
        value = f"a{chr(code)}b"
        should_pass = 0x21 <= code <= 0x7E
        try:
            validate_email_characters(value)
            passed = True
        except ValidationError:
            passed = False
        if passed != should_pass:
            mismatches.append(hex(code))
    assert mismatches == []


@pytest.mark.parametrize(
    "raw",
    [
        "\u0430@x.com",  # Cyrillic a (looks like Latin a)
        "é@x.com",
        "e\u0301@x.com",  # e + combining acute -> composes to non-ASCII e-acute
        "İ@x.com",
        "straße@x.com",
        "用户@x.com",
    ],
)
def test_unicode_local_parts_are_rejected(raw):
    with pytest.raises(ValidationError) as exc:
        prepare_email(raw)
    assert exc.value.code == "email_not_ascii"


@pytest.mark.parametrize("raw", ["user@bücher.de", "user@пример.рф", "user@例え.jp"])
def test_unicode_domains_are_rejected_with_punycode_hint(raw):
    with pytest.raises(ValidationError, match="Punycode") as exc:
        prepare_email(raw)
    assert exc.value.code == "email_not_ascii"


def test_punycode_domains_are_accepted_verbatim_and_never_decoded():
    assert prepare_email("User@XN--BCHER-KVA.DE") == "user@xn--bcher-kva.de"
    assert prepare_email("user@xn--80ak6aa92e.com") == "user@xn--80ak6aa92e.com"
    # The Unicode form and its Punycode form are different strings, and only one is allowed.
    assert prepare_email("user@xn--bcher-kva.de") != "user@bücher.de"


@pytest.mark.parametrize(
    "raw", ["a b@x.com", "a\tb@x.com", "a\x00b@x.com", "a\nb@x.com", "a\x7fb@x.com"]
)
def test_spaces_and_control_characters_are_rejected(raw):
    with pytest.raises(ValidationError) as exc:
        prepare_email(raw)
    assert exc.value.code == "email_invalid_characters"


def test_no_break_space_becomes_a_space_and_is_rejected_when_interior():
    with pytest.raises(ValidationError) as exc:
        prepare_email("a\u00a0b@x.com")
    assert exc.value.code == "email_invalid_characters"


def test_surrounding_whitespace_including_newlines_is_stripped():
    assert prepare_email("  a@x.com\n") == "a@x.com"


def test_fullwidth_and_kelvin_are_accepted_after_normalization():
    assert prepare_email("ＡＢ＠Ｘ．ｃｏｍ") == "ab@x.com"
    assert prepare_email("\u212a@x.com") == "k@x.com"


@pytest.mark.parametrize("raw", [None, "", "   ", "\u00a0"])
def test_empty_emails_raise_value_error(raw):
    with pytest.raises(ValueError, match="email must be set"):
        prepare_email(raw)


@pytest.mark.parametrize("bad", ["no-at-sign", "a@@b.com", "user@", "@x.com"])
def test_invalid_format_is_rejected(bad):
    with pytest.raises(ValidationError):
        prepare_email(bad)


def test_over_length_is_rejected():
    too_long = "a" * (EMAIL_MAX_LENGTH - len("@x.com") + 1) + "@x.com"
    assert len(too_long) == EMAIL_MAX_LENGTH + 1
    with pytest.raises(ValidationError, match="longer than"):
        prepare_email(too_long)


# ---------------------------------------------------------------------------------------------
# UserManager, clean() and save() must apply the SAME rules (no database access)
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("é@x.com", "email_not_ascii"),
        ("user@bücher.de", "email_not_ascii"),
        ("a b@x.com", "email_invalid_characters"),
        ("a\tb@x.com", "email_invalid_characters"),
    ],
)
def test_manager_clean_and_save_reject_identically(no_db_save, raw, code):
    with pytest.raises(ValidationError) as via_manager:
        User.objects.create_user(raw, "pw")
    with pytest.raises(ValidationError) as via_clean:
        User(email=raw).clean()
    with pytest.raises(ValidationError) as via_save:
        User(email=raw).save()
    assert via_manager.value.code == via_clean.value.code == via_save.value.code == code


def test_clean_and_save_normalize_identically(monkeypatch):
    saved = []
    monkeypatch.setattr(AbstractBaseUser, "save", lambda self, *a, **k: saved.append(self.email))
    raw = "ＡＢ＠Ｘ．ｃｏｍ"
    via_clean = User(email=raw)
    via_clean.clean()
    via_save = User(email=raw)
    via_save.save()
    assert via_clean.email == via_save.email == saved[0] == "ab@x.com"


@pytest.mark.parametrize("raw", [None, "", "   ", "\u00a0"])
def test_save_and_create_user_reject_empty_email(no_db_save, raw):
    with pytest.raises(ValueError, match="email must be set"):
        User(email=raw).save()
    with pytest.raises(ValueError, match="email must be set"):
        User.objects.create_user(raw, "pw")


@pytest.mark.parametrize("malformed", ["user@@example.com", "user@example..com", "no-at-sign"])
def test_direct_save_does_not_validate_email_syntax_known_limitation(monkeypatch, malformed):
    """Documented limitation (ACCOUNTS_USER.md 3.2.2): save() checks charset, not syntax.

    Syntax is validated by create_user()/prepare_email() and by field validation
    (full_clean()/clean_fields(), i.e. forms and serializers), not by save() or the database.
    """
    saved = []
    monkeypatch.setattr(AbstractBaseUser, "save", lambda self, *a, **k: saved.append(self.email))
    User(email=malformed).save()
    assert saved == [malformed]  # would proceed to INSERT
    with pytest.raises(ValidationError):
        prepare_email(malformed)
    with pytest.raises(ValidationError):
        User(email=malformed).clean_fields(exclude=["password", "last_login"])


def test_clean_leaves_a_blank_email_for_field_validation():
    user = User(email="   ")
    user.clean()
    assert user.email == ""


@pytest.mark.parametrize("flag", ["is_staff", "is_superuser"])
def test_create_superuser_rejects_non_superuser_flags(flag):
    with pytest.raises(ValueError, match=flag):
        User.objects.create_superuser("root@x.com", "pw", **{flag: False})


# ---------------------------------------------------------------------------------------------
# DB-backed tests: SKIPPED by default. Run ONLY against an isolated PostgreSQL:
#   RUN_DB_CONSTRAINT_TESTS=1 uv run pytest tests/test_accounts_user.py -k db
# ---------------------------------------------------------------------------------------------

BAD_STORED_VALUES = [
    "",  # empty
    "Ali@X.com",  # upper-case
    "bücher@x.com",  # non-ASCII local part
    "user@bücher.de",  # non-ASCII (IDN) domain
    "\u0430@x.com",  # Cyrillic homoglyph
    "ａｂ@x.com",  # fullwidth (not normalized by bypass paths)
    "a b@x.com",  # space
    "a\tb@x.com",  # control character
    "a@x.com\n",  # trailing newline
    "a@x.com\u200b",  # zero-width space
]


def _insert_raw(email):
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO accounts_user "
            "(password, is_superuser, email, full_name, is_active, is_staff, date_joined) "
            "VALUES ('x', false, %s, '', true, false, now())",
            [email],
        )


@db_constraints
@pytest.mark.django_db
def test_db_server_encoding_is_utf8():
    with connection.cursor() as cursor:
        cursor.execute("SHOW server_encoding")
        assert cursor.fetchone()[0] == "UTF8"


@db_constraints
@pytest.mark.django_db
def test_db_translate_expression_matches_the_python_rule_per_code_point():
    mismatches = []
    with connection.cursor() as cursor:
        for code in PROBE_CODE_POINTS:
            cursor.execute(
                "SELECT TRANSLATE(%s, %s, '') = ''", [f"a{chr(code)}b", PRINTABLE_ASCII]
            )
            if cursor.fetchone()[0] != (0x21 <= code <= 0x7E):
                mismatches.append(hex(code))
    assert mismatches == []


@db_constraints
@pytest.mark.django_db
def test_db_regex_alternative_probe_informational():
    """Informational only: the constraint does NOT use a regex. Records how PostgreSQL
    interprets the rejected alternative ``^[\\x21-\\x7e]+$`` on this server."""
    pattern = r"^[\x21-\x7e]+$"
    expected = {"a": True, "!": True, "~": True, " ": False, "\x7f": False, "é": False,
                "ａ": False, "a\n": False, "": False}
    with connection.cursor() as cursor:
        results = {}
        for value in expected:
            cursor.execute("SELECT %s ~ %s", [value, pattern])
            results[value] = cursor.fetchone()[0]
    assert results == expected


@db_constraints
@pytest.mark.django_db
@pytest.mark.parametrize("bad", BAD_STORED_VALUES)
def test_db_rejects_bad_values_on_every_bypass_write_path(bad):
    good = User.objects.create_user("good@x.com", "pw")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create([User(email=bad, password="x")])
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=good.pk).update(email=bad)
    with pytest.raises(IntegrityError), transaction.atomic():
        _insert_raw(bad)


@db_constraints
@pytest.mark.django_db
def test_db_accepts_every_printable_ascii_character_except_uppercase():
    """Proves the generated E'...' literal really contains all 94 characters
    (including quote, backslash, percent and double quote)."""
    failures = []
    for index, char in enumerate(PRINTABLE_ASCII):
        if char.isupper():
            continue
        try:
            with transaction.atomic():
                User.objects.bulk_create([User(email=f"a{char}{index}@x.com", password="x")])
        except IntegrityError:
            failures.append(char)
    assert failures == []


@db_constraints
@pytest.mark.django_db
def test_db_case_insensitive_uniqueness_and_lookup():
    created = User.objects.create_user("User@Example.com", "pw")
    assert created.email == "user@example.com"
    assert User.objects.get_by_natural_key("  USER@EXAMPLE.COM ") == created
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("USER@example.COM", "pw")


@db_constraints
@pytest.mark.django_db
def test_db_punycode_domain_is_stored_verbatim_and_unique():
    created = User.objects.create_user("user@xn--bcher-kva.de", "pw")
    assert User.objects.get(pk=created.pk).email == "user@xn--bcher-kva.de"
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("USER@XN--BCHER-KVA.DE", "pw")
