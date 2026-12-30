"""URL routes for Admin GST/billing/alerts and Customer payment APIs."""

from django.urls import path

from .views import (
    AdminInvoiceDetailView,
    AdminInvoiceListCreateView,
    AdminInvoicePDFView,
    AdminPaymentAlertsView,
    AdminRecordPaymentView,
    AdminRefundView,
    AdminRestaurantSettingView,
    PublicCustomerInvoiceDetailView,
    PublicCustomerInvoiceListView,
    PublicRazorpayCreateOrderView,
    PublicRazorpayVerifyPaymentView,
    RazorpayWebhookView,
)

urlpatterns = [
    path("billing/settings/", AdminRestaurantSettingView.as_view(), name="billing-settings"),
    path("billing/invoices/", AdminInvoiceListCreateView.as_view(), name="billing-invoice-list-create"),
    path("billing/invoices/<int:pk>/", AdminInvoiceDetailView.as_view(), name="billing-invoice-detail"),
    path("billing/invoices/<int:pk>/pdf/", AdminInvoicePDFView.as_view(), name="billing-invoice-pdf"),
    path("billing/invoices/<int:pk>/payments/", AdminRecordPaymentView.as_view(), name="billing-record-payment"),
    path("billing/invoices/<int:pk>/refund/", AdminRefundView.as_view(), name="billing-record-refund"),
    path("billing/alerts/", AdminPaymentAlertsView.as_view(), name="billing-payment-alerts"),
    path("public/billing/invoices/", PublicCustomerInvoiceListView.as_view(), name="public-billing-invoices"),
    path("public/billing/invoices/<int:pk>/", PublicCustomerInvoiceDetailView.as_view(), name="public-billing-invoice-detail"),
    path("public/billing/razorpay/create-order/", PublicRazorpayCreateOrderView.as_view(), name="public-razorpay-create-order"),
    path("public/billing/razorpay/verify/", PublicRazorpayVerifyPaymentView.as_view(), name="public-razorpay-verify"),
    path("billing/webhooks/razorpay/", RazorpayWebhookView.as_view(), name="billing-razorpay-webhook"),
]
