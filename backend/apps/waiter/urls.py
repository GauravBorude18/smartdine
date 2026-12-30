"""URL configuration for Waiter operations, public service requests, and Admin service overview."""

from django.urls import path

from .views import (
    AdminComplaintListView,
    AdminComplaintUpdateView,
    AdminPaymentInquiryAcknowledgeView,
    AdminServiceOverviewView,
    PublicServiceRequestListCreateView,
    WaiterComplaintDetailView,
    WaiterComplaintListCreateView,
    WaiterCompleteCleaningView,
    WaiterDashboardView,
    WaiterPaymentInquiryListCreateView,
    WaiterServeOrderView,
    WaiterServiceRequestDetailView,
    WaiterServiceRequestListCreateView,
    WaiterStartCleaningView,
)

urlpatterns = [
    path("waiter/dashboard/", WaiterDashboardView.as_view(), name="waiter-dashboard"),
    path("waiter/orders/<int:order_id>/serve/", WaiterServeOrderView.as_view(), name="waiter-serve-order"),
    path(
        "waiter/service-requests/",
        WaiterServiceRequestListCreateView.as_view(),
        name="waiter-service-request-list",
    ),
    path(
        "waiter/service-requests/<int:pk>/",
        WaiterServiceRequestDetailView.as_view(),
        name="waiter-service-request-detail",
    ),
    path(
        "waiter/payment-inquiries/",
        WaiterPaymentInquiryListCreateView.as_view(),
        name="waiter-payment-inquiry-list",
    ),
    path("waiter/complaints/", WaiterComplaintListCreateView.as_view(), name="waiter-complaint-list"),
    path("waiter/complaints/<int:pk>/", WaiterComplaintDetailView.as_view(), name="waiter-complaint-detail"),
    path(
        "waiter/tables/<int:table_id>/cleaning/start/",
        WaiterStartCleaningView.as_view(),
        name="waiter-table-cleaning-start",
    ),
    path(
        "waiter/tables/<int:table_id>/cleaning/complete/",
        WaiterCompleteCleaningView.as_view(),
        name="waiter-table-cleaning-complete",
    ),
    path(
        "public/service-requests/",
        PublicServiceRequestListCreateView.as_view(),
        name="public-service-request-list",
    ),
    path("admin/service/overview/", AdminServiceOverviewView.as_view(), name="admin-service-overview"),
    path("admin/complaints/", AdminComplaintListView.as_view(), name="admin-complaint-list"),
    path("admin/complaints/<int:pk>/", AdminComplaintUpdateView.as_view(), name="admin-complaint-detail"),
    path(
        "admin/payment-inquiries/<int:pk>/acknowledge/",
        AdminPaymentInquiryAcknowledgeView.as_view(),
        name="admin-payment-inquiry-acknowledge",
    ),
]
