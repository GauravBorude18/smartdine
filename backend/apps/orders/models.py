"""Order and OrderItem models with item/price snapshotting and concurrency-safe statuses."""

from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.menu.models import MenuItem
from apps.tables.models import RestaurantTable


class Order(models.Model):
    """Customer dining order tied to a table and browser guest session."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        PREPARING = "PREPARING", "Preparing"
        READY = "READY", "Ready"
        SERVED = "SERVED", "Served"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentMode(models.TextChoices):
        ORDER_TIME = "ORDER_TIME", "Order Time"
        AFTER_MEAL = "AFTER_MEAL", "After Meal"

    order_number = models.CharField(max_length=30, unique=True)
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    customer = models.ForeignKey(
        "loyalty.Customer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="orders",
    )
    applied_discount = models.ForeignKey(
        "loyalty.Discount",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    invoice = models.ForeignKey(
        "billing.Invoice",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    payment_mode = models.CharField(
        max_length=20,
        choices=PaymentMode.choices,
        default=PaymentMode.AFTER_MEAL,
    )
    guest_session_token = models.CharField(max_length=64, db_index=True)
    client_request_id = models.CharField(max_length=64, null=True, blank=True)
    customer_name = models.CharField(max_length=100, blank=True, default="")
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    points_redeemed = models.PositiveIntegerField(default=0)
    points_discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    net_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="accepted_orders",
    )
    accepted_at = models.DateTimeField(null=True, blank=True)
    served_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="served_orders",
    )
    served_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rejected_orders",
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True, default="")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "orders_order"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["guest_session_token", "client_request_id"],
                name="uq_order_guest_session_client_request",
            )
        ]

    def __str__(self) -> str:
        return f"{self.order_number} (Table {self.table.table_number} - {self.status})"

    @property
    def can_customer_modify(self) -> bool:
        return self.status == self.Status.PENDING


class OrderItem(models.Model):
    """Snapshot of an ordered menu item with item-level availability and replacement state."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        PREPARING = "PREPARING", "Preparing"
        READY = "READY", "Ready"
        SERVED = "SERVED", "Served"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"
        CANCELLED = "CANCELLED", "Cancelled"
        REPLACED = "REPLACED", "Replaced"

    class UnavailableReason(models.TextChoices):
        OUT_OF_STOCK = "OUT_OF_STOCK", "Out of Stock"
        INGREDIENTS_NOT_AVAILABLE = "INGREDIENTS_NOT_AVAILABLE", "Ingredients Not Available"
        EQUIPMENT_ISSUE = "EQUIPMENT_ISSUE", "Equipment/Machine Issue"
        TEMPORARILY_UNAVAILABLE = "TEMPORARILY_UNAVAILABLE", "Temporarily Unavailable"
        OTHER = "OTHER", "Other"

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )
    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
    )
    item_name_snapshot = models.CharField(max_length=150)
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    special_instructions = models.CharField(max_length=255, blank=True)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    item_status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    unavailable_reason = models.CharField(
        max_length=40,
        choices=UnavailableReason.choices,
        blank=True,
        default="",
    )
    unavailable_remarks = models.CharField(max_length=255, blank=True, default="")
    reported_unavailable_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reported_unavailable_items",
    )
    reported_unavailable_at = models.DateTimeField(null=True, blank=True)
    customer_resolved_at = models.DateTimeField(null=True, blank=True)
    replaced_from = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replacement_items",
    )
    is_replacement = models.BooleanField(default=False)
    price_difference = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    class Meta:
        db_table = "orders_order_item"

    def __str__(self) -> str:
        return f"{self.quantity}x {self.item_name_snapshot} ({self.item_status})"


class OrderItemResolution(models.Model):
    """Immutable audit record of kitchen unavailable reports, customer cancel/replace decisions, and billing adjustments."""

    class Decision(models.TextChoices):
        PENDING = "PENDING", "Pending Customer Choice"
        CANCELLED = "CANCELLED", "Customer Cancelled Item"
        REPLACED = "REPLACED", "Customer Replaced Item"

    class AdjustmentStatus(models.TextChoices):
        NONE = "NONE", "No Adjustment Required"
        REFUND_PENDING = "REFUND_PENDING", "Refund / Credit Pending Admin Review"
        ADDITIONAL_DUE = "ADDITIONAL_DUE", "Additional Amount Due"
        SETTLED = "SETTLED", "Adjustment / Refund Settled"

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="item_resolutions",
    )
    original_order_item = models.ForeignKey(
        OrderItem,
        on_delete=models.CASCADE,
        related_name="resolutions",
    )
    replacement_order_item = models.ForeignKey(
        OrderItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replacement_resolutions",
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="item_unavailable_reports",
    )
    reason_code = models.CharField(
        max_length=40,
        choices=OrderItem.UnavailableReason.choices,
    )
    remarks = models.CharField(max_length=255, blank=True, default="")
    reported_at = models.DateTimeField(auto_now_add=True)

    original_item_name = models.CharField(max_length=150)
    original_quantity = models.PositiveIntegerField()
    original_unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    original_line_total = models.DecimalField(max_digits=10, decimal_places=2)

    decision = models.CharField(
        max_length=20,
        choices=Decision.choices,
        default=Decision.PENDING,
        db_index=True,
    )
    replacement_item_name = models.CharField(max_length=150, blank=True, default="")
    replacement_quantity = models.PositiveIntegerField(null=True, blank=True)
    replacement_unit_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    replacement_line_total = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    price_difference = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00")
    )

    customer_confirmed_by_name = models.CharField(max_length=100, blank=True, default="")
    customer_confirmed_at = models.DateTimeField(null=True, blank=True)

    adjustment_status = models.CharField(
        max_length=25,
        choices=AdjustmentStatus.choices,
        default=AdjustmentStatus.NONE,
        db_index=True,
    )
    adjustment_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00")
    )
    adjustment_notes = models.CharField(max_length=255, blank=True, default="")
    resolved_by_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_item_adjustments",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "orders_order_item_resolution"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.order.order_number}: {self.original_item_name} ({self.decision})"
