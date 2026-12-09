from django.urls import path

from .views import BranchListView, ProductListView, SnapshotListView

urlpatterns = [
    path("branches/", BranchListView.as_view(), name="inventory-branches"),
    path("products/", ProductListView.as_view(), name="inventory-products"),
    path("inventory/snapshots/", SnapshotListView.as_view(), name="inventory-snapshots"),
]
