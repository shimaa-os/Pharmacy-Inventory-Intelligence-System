"""The read-only inventory endpoints (ADR-0013, plan section 6).

* ``GET /api/v1/branches/``            - no query parameter;
* ``GET /api/v1/products/``            - ``page``, ``page_size``, ``search``;
* ``GET /api/v1/inventory/snapshots/`` - ``branch`` (required), ``page``, ``page_size``.

All three require an authenticated user (the project default) and serve only the configured chain
(``INVENTORY_CHAIN_ID``); ``chain_id`` is never part of a response. Anything not listed above is
rejected with HTTP 400 (``QueryParameterAllowListMixin``).
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.views import APIView

from ..runtime import get_runtime
from ..services import snapshot_items
from .clock import evaluation_time
from .errors import invalid_parameter, missing_parameter
from .pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, StandardPagination, single_page
from .params import SEARCH_MAX_LENGTH, QueryParameterAllowListMixin
from .serializers import (
    BranchPageSerializer,
    BranchSerializer,
    ErrorSerializer,
    ProductPageSerializer,
    ProductSerializer,
    SnapshotPageSerializer,
    SnapshotSerializer,
)

PAGE = OpenApiParameter(
    "page", OpenApiTypes.INT, OpenApiParameter.QUERY, description="Page number, starting at 1."
)
PAGE_SIZE = OpenApiParameter(
    "page_size",
    OpenApiTypes.INT,
    OpenApiParameter.QUERY,
    description=f"Items per page: 1 to {MAX_PAGE_SIZE}, default {DEFAULT_PAGE_SIZE}.",
)
SEARCH = OpenApiParameter(
    "search",
    OpenApiTypes.STR,
    OpenApiParameter.QUERY,
    description=f"Part of a product name, at most {SEARCH_MAX_LENGTH} characters.",
)
BRANCH = OpenApiParameter(
    "branch", OpenApiTypes.STR, OpenApiParameter.QUERY, required=True, description="A branch id."
)
ERRORS = {
    400: ErrorSerializer,
    403: ErrorSerializer,
}


class BranchListView(QueryParameterAllowListMixin, APIView):
    allowed_query_params = frozenset()

    @extend_schema(operation_id="branches_list", responses={200: BranchPageSerializer, **ERRORS})
    def get(self, request):
        branches = get_runtime().dataset.branches
        return single_page(BranchSerializer(branches, many=True).data)


class ProductListView(QueryParameterAllowListMixin, APIView):
    allowed_query_params = frozenset({"page", "page_size", "search"})

    @extend_schema(
        operation_id="products_list",
        parameters=[PAGE, PAGE_SIZE, SEARCH],
        responses={200: ProductPageSerializer, **ERRORS},
    )
    def get(self, request):
        search = request.query_params.get("search")
        if search is not None and len(search) > SEARCH_MAX_LENGTH:
            raise invalid_parameter("search")
        products = get_runtime().dataset.search_products(search)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(list(products), request, view=self)
        return paginator.get_paginated_response(ProductSerializer(page, many=True).data)


class SnapshotListView(QueryParameterAllowListMixin, APIView):
    allowed_query_params = frozenset({"branch", "page", "page_size"})

    @extend_schema(
        operation_id="inventory_snapshots_list",
        parameters=[BRANCH, PAGE, PAGE_SIZE],
        responses={200: SnapshotPageSerializer, **ERRORS},
    )
    def get(self, request):
        branch = request.query_params.get("branch")
        if branch is None:
            raise missing_parameter("branch")
        runtime = get_runtime()
        if not runtime.dataset.has_branch(branch):  # also covers an empty value and another chain
            raise invalid_parameter("branch")
        items = snapshot_items(runtime, branch, evaluation_time(runtime.config))
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response(SnapshotSerializer(page, many=True).data)
