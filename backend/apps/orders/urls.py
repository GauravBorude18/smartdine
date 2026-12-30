"""URL routes for customer public table/menu/order endpoints and kitchen queue."""

from django.urls import path

from .views import (
    AdminItemResolutionAcknowledgeView,
    AdminItemResolutionListView,
    AdminOrderListView,
    KitchenOrderItemStatusView,
    KitchenOrderItemUnavailableView,
    KitchenOrderListView,
    KitchenOrderStatusUpdateView,
    PublicMenuListView,
    PublicOrderDetailView,
    PublicOrderItemCancelView,
    PublicOrderItemReplaceView,
    PublicOrderListCreateView,
    PublicTableResolveView,
)

urlpatterns = [
    path("public/tables/<str:qr_token>/", PublicTableResolveView.as_view(), name="public-table-resolve"),
    path("public/menu/", PublicMenuListView.as_view(), name="public-menu-list"),
    path("public/orders/", PublicOrderListCreateView.as_view(), name="public-order-list-create"),
    path("public/orders/<int:pk>/", PublicOrderDetailView.as_view(), name="public-order-detail"),
    path(
        "public/orders/<int:order_id>/items/<int:item_id>/cancel/",
        PublicOrderItemCancelView.as_view(),
        name="public-order-item-cancel",
    ),
    path(
        "public/orders/<int:order_id>/items/<int:item_id>/replace/",
        PublicOrderItemReplaceView.as_view(),
        name="public-order-item-replace",
    ),
    path("kitchen/orders/", KitchenOrderListView.as_view(), name="kitchen-order-list"),
    path("kitchen/orders/<int:pk>/status/", KitchenOrderStatusUpdateView.as_view(), name="kitchen-order-status"),
    path(
        "kitchen/order-items/<int:item_id>/unavailable/",
        KitchenOrderItemUnavailableView.as_view(),
        name="kitchen-order-item-unavailable",
    ),
    path(
        "kitchen/order-items/<int:item_id>/status/",
        KitchenOrderItemStatusView.as_view(),
        name="kitchen-order-item-status",
    ),
    path("admin/orders/", AdminOrderListView.as_view(), name="admin-order-list"),
    path("admin/item-resolutions/", AdminItemResolutionListView.as_view(), name="admin-item-resolution-list"),
    path(
        "admin/item-resolutions/<int:pk>/acknowledge-adjustment/",
        AdminItemResolutionAcknowledgeView.as_view(),
        name="admin-item-resolution-acknowledge",
    ),
]
