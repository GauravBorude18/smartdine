"""Models for configurable GST settings, immutable invoices, payments, audits, and reminders."""

from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.tables.models import RestaurantTable


class RestaurantSetting(models.Model):
    """Configurable restaurant metadata and default CGST/SGST tax settings."""

    restaurant_name = models.CharField(max_length=150, default="SmartDine Restaurant")
    address = models.TextField(blank=True, default="123 Main Street, Culinary District")
    phone = models.CharField(max_length=25, blank=True, default="")
    gstin = models.CharField(max_length=20, blank=True, default="")
    default_cgst_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("2.50"),
    )
    default_sgst_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("2.50"),
    )
    gst_enabled = models.BooleanField(default=True)
    invoice_footer = models.CharField(
        max_length=255,
        blank=True,
        default="Thank you for dining with SmartDine!",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "billing_restaurant_setting"

    @classmethod
    def get_active(cls) -> "RestaurantSetting":
        setting = cls.objects.order_by("id").first()
        if setting is None:
            setting = cls.objects.create()
        return setting


class Invoice(models.Model):
    """Single-order or consolidated table-visit GST invoice with preserved historical snapshots."""

    class PaymentStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partially Paid"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    class BillStatus(models.TextChoices):
        OPEN = "OPEN", "Open"
        COMPLETED = "COMPLETED", "Completed"

    class InvoiceType(models.TextChoices):
        SINGLE_ORDER = "SINGLE_ORDER", "Single Order"
        CONSOLIDATED_TABLE = "CONSOLIDATED_TABLE", "Consolidated Table Visit"

    invoice_number = models.CharField(max_length=40, unique=True)
    invoice_type = models.CharField(
        max_length=25,
        choices=InvoiceType.choices,
        default=InvoiceType.SINGLE_ORDER,
    )
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    customer = models.ForeignKey(
        "loyalty.Customer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    guest_session_token = models.CharField(max_length=64, blank=True, default="", db_index=True)

    # Preserved historical snapshots
    restaurant_name_snapshot = models.CharField(max_length=150)
    restaurant_address_snapshot = models.TextField(blank=True, default="")
    restaurant_phone_snapshot = models.CharField(max_length=25, blank=True, default="")
    restaurant_gstin_snapshot = models.CharField(max_length=20, blank=True, default="")
    table_number_snapshot = models.CharField(max_length=20)
    customer_name_snapshot = models.CharField(max_length=100, blank=True, default="")
    customer_mobile_snapshot = models.CharField(max_length=15, blank=True, default="")
    order_numbers_snapshot = models.JSONField(default=list)
    items_snapshot = models.JSONField(default=list)

    # Monetary Decimal fields
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    points_redeemed = models.PositiveIntegerField(default=0)
    points_discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    taxable_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    cgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    cgst_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    sgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    sgst_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    grand_total = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    outstanding_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))

    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
        db_index=True,
    )
    bill_status = models.CharField(
        max_length=20,
        choices=BillStatus.choices,
        default=BillStatus.OPEN,
        db_index=True,
    )
    served_at = models.DateTimeField(null=True, blank=True, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    pdf_file_a4 = models.FileField(upload_to="invoices/a4/", null=True, blank=True)
    pdf_file_thermal = models.FileField(upload_to="invoices/thermal/", null=True, blank=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generated_invoices",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "billing_invoice"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.invoice_number} (Table {self.table_number_snapshot} - {self.payment_status})"


class Payment(models.Model):
    """Individual verified, pending, failed, or refunded payment transaction."""

    class Method(models.TextChoices):
        CASH = "CASH", "Cash"
        UPI = "UPI", "UPI"
        CARD = "CARD", "Card"
        RAZORPAY = "RAZORPAY", "Razorpay"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partially Paid"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    class Mode(models.TextChoices):
        ORDER_TIME = "ORDER_TIME", "Order Time"
        AFTER_MEAL = "AFTER_MEAL", "After Meal"

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="order_time_payments",
    )
    customer = models.ForeignKey(
        "loyalty.Customer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )
    payment_mode = models.CharField(
        max_length=20,
        choices=Mode.choices,
        default=Mode.AFTER_MEAL,
    )
    payment_method = models.CharField(
        max_length=20,
        choices=Method.choices,
        default=Method.CASH,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_reference = models.CharField(max_length=120, blank=True, default="")
    gateway_order_id = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    gateway_payment_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    gateway_signature = models.CharField(max_length=255, blank=True, default="")
    idempotency_key = models.CharField(max_length=80, unique=True, null=True, blank=True)
    remarks = models.CharField(max_length=255, blank=True, default="")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payments",
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "billing_payment"
        ordering = ["-created_at"]


class PaymentAuditLog(models.Model):
    """Immutable audit log of invoice state transitions, manual cash entries, and refunds."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="audit_logs",
    )
    payment = models.ForeignKey(
        Payment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=50)
    old_status = models.CharField(max_length=30, blank=True, default="")
    new_status = models.CharField(max_length=30, blank=True, default="")
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "billing_payment_audit_log"
        ordering = ["-created_at"]


class WebhookEventLog(models.Model):
    """Tracks processed gateway webhook IDs for strict idempotency."""

    provider = models.CharField(max_length=30, default="razorpay")
    event_id = models.CharField(max_length=120, unique=True)
    event_type = models.CharField(max_length=80)
    payload = models.JSONField(default=dict)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "billing_webhook_event_log"
        ordering = ["-processed_at"]


class PaymentReminder(models.Model):
    """Tracks unpaid bill reminder stages (30m, 1h, hourly) without duplicates."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="reminders",
    )
    reminder_stage = models.PositiveIntegerField()
    message = models.CharField(max_length=255)
    sent_at = models.DateTimeField(auto_now_add=True)
    is_acknowledged = models.BooleanField(default=False)

    class Meta:
        db_table = "billing_payment_reminder"
        ordering = ["-sent_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "reminder_stage"],
                name="uq_invoice_reminder_stage",
            )
        ]
