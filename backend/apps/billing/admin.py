"""Django Admin registration for SmartDine billing, invoices, payments, and reminders."""

from django.contrib import admin

from .models import (
    Invoice,
    Payment,
    PaymentAuditLog,
    PaymentReminder,
    RestaurantSetting,
    WebhookEventLog,
)


@admin.register(RestaurantSetting)
class RestaurantSettingAdmin(admin.ModelAdmin):
    list_display = ("restaurant_name", "gstin", "default_cgst_rate", "default_sgst_rate", "gst_enabled")


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "table_number_snapshot",
        "customer_name_snapshot",
        "grand_total",
        "paid_amount",
        "outstanding_amount",
        "payment_status",
        "bill_status",
        "created_at",
    )
    list_filter = ("payment_status", "bill_status", "invoice_type")
    search_fields = ("invoice_number", "customer_name_snapshot", "customer_mobile_snapshot")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "invoice", "order", "payment_method", "payment_mode", "status", "amount", "paid_at")
    list_filter = ("payment_method", "payment_mode", "status")


@admin.register(PaymentAuditLog)
class PaymentAuditLogAdmin(admin.ModelAdmin):
    list_display = ("invoice", "action", "old_status", "new_status", "amount", "actor", "created_at")


@admin.register(PaymentReminder)
class PaymentReminderAdmin(admin.ModelAdmin):
    list_display = ("invoice", "reminder_stage", "sent_at", "is_acknowledged")


@admin.register(WebhookEventLog)
class WebhookEventLogAdmin(admin.ModelAdmin):
    list_display = ("provider", "event_id", "event_type", "processed_at")
