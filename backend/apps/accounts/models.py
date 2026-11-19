"""Global user identity.

Design: docs/design/ACCOUNTS_USER.md. A user has NO tenant fields: the link to a
chain/branch lives only in ``Membership`` (planned for P4).

Email policy (prototype, approved by the owner): printable ASCII only. Internationalized
domains must be entered explicitly as IDNA/Punycode (``xn--...``); nothing is converted.
"""

import unicodedata

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import models
from django.db.models.functions import Lower
from django.db.models.lookups import Exact

EMAIL_MAX_LENGTH = 254

# The 94 printable ASCII characters '!'..'~' (no space, no control characters).
# Single source of truth for BOTH the Python validation and the database CHECK constraint.
PRINTABLE_ASCII = "".join(chr(code) for code in range(0x21, 0x7F))
_PRINTABLE_ASCII_SET = frozenset(PRINTABLE_ASCII)

NON_ASCII_MESSAGE = (
    "Email must contain only ASCII characters. Internationalized domain names must be "
    "entered explicitly in IDNA/Punycode form (for example 'user@xn--bcher-kva.de')."
)


def normalize_email(value):
    """Single source of truth for email normalization (idempotent).

    Order: NFKC -> strip -> lower-case -> NFKC. ``None`` becomes ``""``; callers decide
    whether an empty result is acceptable (``save()`` and ``create_user()`` reject it).
    ASCII validation is a separate step: see ``validate_email_characters``.
    """
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).strip().lower()
    return unicodedata.normalize("NFKC", text)


def validate_email_characters(value):
    """Reject anything outside printable ASCII. ``value`` must already be normalized."""
    if not value.isascii():
        raise ValidationError(NON_ASCII_MESSAGE, code="email_not_ascii")
    if not set(value) <= _PRINTABLE_ASCII_SET:
        raise ValidationError(
            "Email must not contain spaces or control characters.",
            code="email_invalid_characters",
        )


def validate_email_length(value):
    """Reject an email longer than the column allows. ``value`` must already be normalized."""
    if len(value) > EMAIL_MAX_LENGTH:
        raise ValidationError(f"Email is longer than {EMAIL_MAX_LENGTH} characters.")


def prepare_email(email):
    """Normalize and fully validate an email for account creation (no database access)."""
    email = normalize_email(email)
    if not email:
        raise ValueError("The email must be set.")
    validate_email_length(email)
    validate_email_characters(email)
    validate_email(email)
    return email


def _email_without_printable_ascii():
    """SQL ``TRANSLATE(email, <94 printable ASCII chars>, '')``.

    Deletes every allowed character; the result is '' only if the email contained nothing
    else. Plain character comparison: no regex engine, no ranges, no collation or locale.
    """
    return models.Func(
        models.F("email"),
        models.Value(PRINTABLE_ASCII),
        models.Value(""),
        function="TRANSLATE",
        output_field=models.CharField(),
    )


class UserManager(BaseUserManager):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        return normalize_email(email)

    def _create_user(self, email, password, **extra_fields):
        email = prepare_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)

    def get_by_natural_key(self, username):
        # Exact match: stored emails are already lower-case (CHECK constraint) and the input is
        # normalized the same way, so this equals a case-insensitive match and, unlike
        # ``email__iexact`` (UPPER()), can use the unique index on ``email`` (audit F13).
        return self.get(email=self.normalize_email(username))


class User(AbstractBaseUser, PermissionsMixin):
    """Login identity. ``is_staff`` grants Django-admin access only, never tenant data.

    ``PermissionsMixin`` groups/permissions are NOT the RBAC mechanism; authorization
    will be ``Membership.role`` + scope.
    """

    id = models.BigAutoField(primary_key=True)
    # unique=True is required by Django's auth.E003 check; the case-insensitive
    # guarantee is the Lower(email) constraint below.
    email = models.EmailField(max_length=EMAIL_MAX_LENGTH, unique=True)
    full_name = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        constraints = [
            # Case-insensitive uniqueness, enforced by PostgreSQL on every write path.
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique"),
            # Empty emails are never valid (the plain unique index would allow exactly one "").
            models.CheckConstraint(
                condition=~models.Q(email=""), name="accounts_user_email_not_empty"
            ),
            # Stored value must already be lower-case: bypass paths (bulk_create, update(),
            # loaddata, raw SQL) fail loudly instead of storing un-normalized emails.
            models.CheckConstraint(
                condition=models.Q(email=Lower("email")), name="accounts_user_email_is_lowercase"
            ),
            # Printable ASCII only (no non-ASCII, spaces or control chars), on every write path.
            models.CheckConstraint(
                condition=models.Q(Exact(_email_without_printable_ascii(), models.Value(""))),
                name="accounts_user_email_printable_ascii",
            ),
        ]

    def clean_fields(self, exclude=None):
        # Django runs clean_fields() BEFORE clean(): normalize first so the field validators see the
        # value that create_user()/save() would store (audit F4). Respect ``exclude``.
        if exclude is None or "email" not in exclude:
            self.email = normalize_email(self.email)
        super().clean_fields(exclude=exclude)

    def clean(self):
        super().clean()
        self.email = normalize_email(self.email)
        if self.email:  # a blank email is reported by field validation (full_clean)
            validate_email_characters(self.email)

    def save(self, *args, **kwargs):
        """Normalize the email and reject an invalid one before the INSERT/UPDATE.

        Exceptions: ``ValueError`` only when the email is missing (as in ``create_user``);
        ``ValidationError`` for an email longer than ``EMAIL_MAX_LENGTH`` or with characters
        outside printable ASCII. Email *syntax* is not checked here (see
        docs/design/ACCOUNTS_USER.md section 3.2.2).
        """
        self.email = normalize_email(self.email)
        if not self.email:
            raise ValueError("The email must be set.")
        validate_email_length(self.email)
        validate_email_characters(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email
