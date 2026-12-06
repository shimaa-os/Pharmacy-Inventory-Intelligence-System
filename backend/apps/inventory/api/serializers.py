"""Response shapes of the read-only inventory API (ADR-0013). They are documented in OpenAPI.

``freshness`` and ``issue`` are generated from the domain enums, so the documented values cannot
differ from the ones the domain returns. ``chain_id`` is never exposed.
"""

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


class _Envelope(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)


class BranchPageSerializer(_Envelope):
    results = BranchSerializer(many=True)


class ProductPageSerializer(_Envelope):
    results = ProductSerializer(many=True)


class SnapshotPageSerializer(_Envelope):
    results = SnapshotSerializer(many=True)
