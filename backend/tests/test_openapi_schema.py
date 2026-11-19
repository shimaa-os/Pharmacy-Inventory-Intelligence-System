"""The OpenAPI schema generates with no warnings or errors (audit F10). Database-free."""

import os

from django.core.management import call_command


def test_openapi_schema_generates_without_warnings_or_errors():
    # ``--fail-on-warn`` raises SchemaGenerationError on any warning or error.
    call_command("spectacular", "--fail-on-warn", "--file", os.devnull)
