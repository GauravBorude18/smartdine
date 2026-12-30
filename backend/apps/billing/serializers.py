"""Serializers for GST settings, invoices, payments, audit logs, and Razorpay flows."""

from rest_framework import serializers

from .models import (
    Invoice,
    Payment,
    PaymentAuditLog,
    PaymentReminder,
    RestaurantSetting,
)


class RestaurantSettingSerializer(serializers.ModelSerializer):
    """Admin serializer for configurable restaurant GST and invoice header settings."""

    class Meta:
        model = RestaurantSetting
        fields = (
            "id",
            "restaurant_name",
            "address",
            "phone",
            "gstin",
            "default_cgst_rate",
            "default_sgst_rate",
            "gst_enabled",
            "invoice_footer",
            "updated_at",
        )
        read_only_fields = ("id", "updated_at")


class PaymentSerializer(serializers.ModelSerializer):
    """Transaction record serializer."""

    recorded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            "id",
            "invoice",
            "order",
            "payment_mode",
            "payment_method",
            "status",
            "amount",
            "transaction_reference",
            "gateway_order_id",
            "gateway_payment_id",
            "remarks",
            "recorded_by_name",
            "paid_at",
            "created_at",
        )

    def get_recorded_by_name(self, obj) -> str | None:
        return obj.recorded_by.full_name if obj.recorded_by else None


class PaymentAuditLogSerializer(serializers.ModelSerializer):
    """Audit trail serializer for manual adjustments, refunds, and gateway verifications."""

    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = PaymentAuditLog
        fields = (
            "id",
            "action",
            "old_status",
            "new_status",
            "amount",
            "actor_name",
            "notes",
            "created_at",
        )

    def get_actor_name(self, obj) -> str | None:
        return obj.actor.full_name if obj.actor else "System"


class PaymentReminderSerializer(serializers.ModelSerializer):
    """Reminder audit entry serializer."""

    class Meta:
        model = PaymentReminder
        fields = ("id", "reminder_stage", "message", "sent_at", "is_acknowledged")


class AdminInvoiceSerializer(serializers.ModelSerializer):
    """Full Admin invoice serializer including customer contact, payments, audits, and kitchen status."""

    payments = PaymentSerializer(many=True, read_only=True)
    audit_logs = PaymentAuditLogSerializer(many=True, read_only=True)
    reminders = PaymentReminderSerializer(many=True, read_only=True)
    kitchen_statuses = serializers.SerializerMethodField()
    elapsed_unpaid_minutes = serializers.SerializerMethodField()
    overpaid_refund_pending = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = (
            "id",
            "invoice_number",
            "invoice_type",
            "table",
            "table_number_snapshot",
            "customer",
            "customer_name_snapshot",
            "customer_mobile_snapshot",
            "restaurant_name_snapshot",
            "restaurant_address_snapshot",
            "restaurant_phone_snapshot",
            "restaurant_gstin_snapshot",
            "order_numbers_snapshot",
            "items_snapshot",
            "subtotal",
            "discount_amount",
            "points_redeemed",
            "points_discount_amount",
            "taxable_amount",
            "cgst_rate",
            "cgst_amount",
            "sgst_rate",
            "sgst_amount",
            "grand_total",
            "paid_amount",
            "outstanding_amount",
            "overpaid_refund_pending",
            "payment_status",
            "bill_status",
            "kitchen_statuses",
            "elapsed_unpaid_minutes",
            "served_at",
            "paid_at",
            "payments",
            "audit_logs",
            "reminders",
            "created_at",
            "updated_at",
        )

    def get_kitchen_statuses(self, obj) -> list[str]:
        return list(obj.orders.values_list("status", flat=True))

    def get_elapsed_unpaid_minutes(self, obj) -> int:
        from django.utils import timezone

        if obj.payment_status == Invoice.PaymentStatus.PAID or obj.outstanding_amount <= 0:
            return 0
        ref = obj.served_at or obj.created_at
        return max(0, int((timezone.now() - ref).total_seconds() // 60))

    def get_overpaid_refund_pending(self, obj) -> str:
        from decimal import Decimal

        excess = obj.paid_amount - obj.grand_total
        if excess > Decimal("0.00"):
            return str(excess.quantize(Decimal("0.01")))
        return "0.00"


class CustomerInvoiceSerializer(serializers.ModelSerializer):
    """Customer-scoped invoice view for verified table guest session."""

    payments = PaymentSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = (
            "id",
            "invoice_number",
            "invoice_type",
            "table_number_snapshot",
            "customer_name_snapshot",
            "customer_mobile_snapshot",
            "restaurant_name_snapshot",
            "restaurant_address_snapshot",
            "restaurant_gstin_snapshot",
            "order_numbers_snapshot",
            "items_snapshot",
            "subtotal",
            "discount_amount",
            "points_redeemed",
            "points_discount_amount",
            "taxable_amount",
            "cgst_rate",
            "cgst_amount",
            "sgst_rate",
            "sgst_amount",
            "grand_total",
            "paid_amount",
            "outstanding_amount",
            "payment_status",
            "bill_status",
            "served_at",
            "paid_at",
            "payments",
            "created_at",
        )


class InvoiceCreateInputSerializer(serializers.Serializer):
    """Admin input for single-order or consolidated table-visit invoice creation."""

    table_id = serializers.IntegerField(required=False)
    order_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
    )


class AdminRecordPaymentSerializer(serializers.Serializer):
    """Admin manual cash/UPI/card payment entry payload."""

    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    payment_method = serializers.ChoiceField(
        choices=[Payment.Method.CASH, Payment.Method.UPI, Payment.Method.CARD]
    )
    transaction_reference = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    remarks = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class AdminRefundSerializer(serializers.Serializer):
    """Admin refund entry payload."""

    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    remarks = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class RazorpayCreateOrderSerializer(serializers.Serializer):
    """Customer payload to initiate Razorpay checkout order."""

    invoice_id = serializers.IntegerField(required=False, allow_null=True)
    order_id = serializers.IntegerField(required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)


class RazorpayVerifySerializer(serializers.Serializer):
    """Customer callback verification payload for HMAC-SHA256 validation."""

    razorpay_order_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(max_length=100)
    razorpay_signature = serializers.CharField(max_length=255)
