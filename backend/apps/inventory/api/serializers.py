"""Response shapes of the read-only inventory API (ADR-0013). They are documented in OpenAPI.

``freshness`` and ``issue`` are generated from the domain enums, so the documented values cannot
differ from the ones the domain returns. ``chain_id`` is never exposed.
"""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from domain.freshness import FreshnessIssue, FreshnessStatus

FRESHNESS_VALUES = [status.value for status in FreshnessStatus]
ISSUE_VALUES = [issue.value for issue in FreshnessIssue]


class BranchSerializer(serializers.Serializer):
    branch_id = serializers.CharField()
    name = serializers.CharField()


class ProductSerializer(serializers.Serializer):
    product_id = serializers.CharField()
    name = serializers.CharField()
    dosage_form = serializers.CharField()
    route = serializers.CharField()


class SnapshotSerializer(serializers.Serializer):
    product_id = serializers.CharField()
    product_name = serializers.CharField()
    quantity = serializers.IntegerField()
    as_of = serializers.DateTimeField(allow_null=True)
    freshness = serializers.ChoiceField(choices=FRESHNESS_VALUES)
    issue = serializers.ChoiceField(choices=ISSUE_VALUES, allow_null=True)


class ErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()
    code = serializers.CharField()


@extend_schema_field({"type": "string", "format": "uri-reference"})
class RelativeURLField(serializers.CharField):
    """A URL relative to the API root, for example ``/api/v1/products/?page=2``; null at the edges.

    The pagination links are relative, so the schema documents ``uri-reference`` and not
    ``URLField``'s absolute ``uri``.
    """


class _Envelope(serializers.Serializer):
    count = serializers.IntegerField()
    next = RelativeURLField(allow_null=True)
    previous = RelativeURLField(allow_null=True)


class BranchPageSerializer(_Envelope):
    results = BranchSerializer(many=True)


class ProductPageSerializer(_Envelope):
    results = ProductSerializer(many=True)


class SnapshotPageSerializer(_Envelope):
    results = SnapshotSerializer(many=True)
