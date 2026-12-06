"""The OpenAPI schema agrees with the approved contract (ADR-0013 H5, H8 to H10; plan section 6).

The schema is generated with the inventory API mounted (``tests.inventory.urls``), with
``--fail-on-warn`` and ``--validate``: a warning (for example about the nullable enum) fails it.
"""

import json

import pytest
from django.core.management import call_command

from apps.inventory.api.views import BranchListView, ProductListView, SnapshotListView
from domain.freshness import FreshnessIssue, FreshnessStatus

PATHS = {
    "/api/v1/branches/": (BranchListView, set(), set()),
    "/api/v1/products/": (ProductListView, {"page", "page_size", "search"}, set()),
    "/api/v1/inventory/snapshots/": (SnapshotListView, {"branch", "page", "page_size"}, {"branch"}),
}
ISSUE_VALUES = ["missing_as_of", "invalid_as_of", "future_as_of"]


@pytest.fixture(scope="module")
def schema(tmp_path_factory):
    out = tmp_path_factory.mktemp("schema") / "schema.json"
    call_command(
        "spectacular",
        "--urlconf",
        "tests.inventory.urls",
        "--format",
        "openapi-json",
        "--file",
        str(out),
        "--fail-on-warn",
        "--validate",
    )
    return json.loads(out.read_text(encoding="utf-8"))


def operation(schema, path):
    return schema["paths"][path]["get"]


def test_the_schema_documents_exactly_the_three_data_endpoints(schema):
    data_paths = {p for p in schema["paths"] if p.startswith("/api/v1/")}
    assert data_paths == set(PATHS)
    for path in PATHS:
        assert set(schema["paths"][path]) == {"get"}  # read-only


@pytest.mark.parametrize("path", list(PATHS))
def test_the_documented_query_parameters_are_exactly_the_allowed_ones(schema, path):
    view, allowed, required = PATHS[path]
    documented = {p["name"]: p for p in operation(schema, path).get("parameters", [])}
    assert set(documented) == allowed == set(view.allowed_query_params)
    assert {name for name, p in documented.items() if p.get("required")} == required
    assert all(p["in"] == "query" for p in documented.values())


@pytest.mark.parametrize("path", [p for p in PATHS if PATHS[p][1]])
def test_page_and_page_size_are_integers_and_search_is_a_string(schema, path):
    documented = {p["name"]: p for p in operation(schema, path)["parameters"]}
    assert documented["page"]["schema"]["type"] == "integer"
    if "page_size" in documented:
        assert documented["page_size"]["schema"]["type"] == "integer"
        assert "200" in documented["page_size"]["description"]
        assert "50" in documented["page_size"]["description"]
    if "search" in documented:
        assert documented["search"]["schema"]["type"] == "string"
        assert "100" in documented["search"]["description"]


@pytest.mark.parametrize("page", ["BranchPage", "ProductPage", "SnapshotPage"])
def test_the_pagination_links_are_documented_as_relative_urls(schema, page):
    """F6: the links really are relative (``/api/v1/...``), so the schema says ``uri-reference``."""
    properties = schema["components"]["schemas"][page]["properties"]
    for name in ("next", "previous"):
        assert properties[name]["format"] == "uri-reference"
        assert properties[name]["nullable"] is True


def test_none_of_the_rejected_parameters_is_documented_as_accepted(schema):
    rejected = {"time", "dataset", "evaluation_time", "reference_time", "mode", "format"}
    for path in PATHS:
        names = {p["name"] for p in operation(schema, path).get("parameters", [])}
        assert not names & rejected


@pytest.mark.parametrize("path", list(PATHS))
def test_the_400_and_403_responses_use_the_common_error_schema(schema, path):
    responses = operation(schema, path)["responses"]
    assert {"200", "400", "403"} <= set(responses)
    for status in ("400", "403"):
        ref = responses[status]["content"]["application/json"]["schema"]["$ref"]
        assert ref == "#/components/schemas/Error"


def test_the_error_schema_is_exactly_detail_and_code(schema):
    error = schema["components"]["schemas"]["Error"]
    assert set(error["properties"]) == {"detail", "code"}
    assert set(error["required"]) == {"detail", "code"}


def test_the_issue_is_a_nullable_enum_with_exactly_the_three_values(schema):
    issue = schema["components"]["schemas"]["Snapshot"]["properties"]["issue"]
    assert issue["nullable"] is True
    refs = {item["$ref"].rsplit("/", 1)[1] for item in issue["oneOf"]}
    assert refs == {"IssueEnum", "NullEnum"}
    assert schema["components"]["schemas"]["IssueEnum"]["enum"] == ISSUE_VALUES
    assert schema["components"]["schemas"]["NullEnum"]["enum"] == [None]
    assert "issue" in schema["components"]["schemas"]["Snapshot"]["required"]


def test_the_documented_enums_are_the_domains_own_values(schema):
    components = schema["components"]["schemas"]
    assert components["IssueEnum"]["enum"] == [i.value for i in FreshnessIssue] == ISSUE_VALUES
    assert components["FreshnessEnum"]["enum"] == [s.value for s in FreshnessStatus]
    assert components["FreshnessEnum"]["enum"] == ["fresh", "stale", "unknown"]


def test_the_snapshot_fields_are_exactly_the_approved_ones_and_chain_id_is_absent(schema):
    components = schema["components"]
    assert list(components["schemas"]["Snapshot"]["properties"]) == [
        "product_id",
        "product_name",
        "quantity",
        "as_of",
        "freshness",
        "issue",
    ]
    assert components["schemas"]["Snapshot"]["properties"]["as_of"]["nullable"] is True
    assert set(components["schemas"]["Branch"]["properties"]) == {"branch_id", "name"}
    assert set(components["schemas"]["Product"]["properties"]) == {
        "product_id",
        "name",
        "dosage_form",
        "route",
    }
    assert "chain_id" not in json.dumps(components)


@pytest.mark.parametrize("name", ["BranchPage", "ProductPage", "SnapshotPage"])
def test_the_list_envelope_is_count_next_previous_results(schema, name):
    page = schema["components"]["schemas"][name]
    assert list(page["properties"]) == ["count", "next", "previous", "results"]
    assert page["properties"]["next"]["nullable"] is True
    assert page["properties"]["previous"]["nullable"] is True


def test_authentication_is_documented_as_the_session_cookie(schema):
    assert "cookieAuth" in schema["components"]["securitySchemes"]
    assert {"cookieAuth": []} in operation(schema, "/api/v1/branches/")["security"]
