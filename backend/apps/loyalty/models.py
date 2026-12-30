"""Models for verified dining customers, name audits, OTP challenges, discounts, and usage logs."""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class Customer(models.Model):
    """Returning dining customer keyed by verified Indian mobile number."""

    mobile_number = models.CharField(max_length=15, unique=True)
    full_name = models.CharField(max_length=100, db_index=True)
    is_phone_verified = models.BooleanField(default=True)
    first_verified_at = models.DateTimeField(null=True, blank=True)
    last_visit_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "loyalty_customer"
        ordering = ["-last_visit_at", "-created_at"]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.mobile_number})"


class CustomerNameAudit(models.Model):
    """Audit trail whenever a verified customer updates their saved full name."""

    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="name_audits",
    )
    old_name = models.CharField(max_length=100)
    new_name = models.CharField(max_length=100)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "loyalty_customer_name_audit"
        ordering = ["-changed_at"]


class CustomerPhoneVerification(models.Model):
    """Temporary OTP verification challenge bound to a mobile number and guest session."""

    mobile_number = models.CharField(max_length=15, db_index=True)
    guest_session_token = models.CharField(max_length=64, db_index=True)
    otp_hash = models.CharField(max_length=128)
    attempts = models.PositiveSmallIntegerField(default=0)
    is_verified = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "loyalty_customer_phone_verification"
        ordering = ["-created_at"]

    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at


class Discount(models.Model):
    """Configurable Admin discount rule for loyalty tiers and promotions."""

    class RuleType(models.TextChoices):
        FIRST_ORDER = "FIRST_ORDER", "First Order"
        SECOND_ORDER = "SECOND_ORDER", "Second Order"
        REPEAT_ORDER = "REPEAT_ORDER", "Repeat Order"
        PROMOTIONAL = "PROMOTIONAL", "Promotional"

    class DiscountType(models.TextChoices):
        PERCENTAGE = "PERCENTAGE", "Percentage"
        FIXED = "FIXED", "Fixed Amount"

    name = models.CharField(max_length=120)
    promo_code = models.CharField(max_length=30, unique=True, null=True, blank=True)
    description = models.TextField(blank=True, default="")
    rule_type = models.CharField(
        max_length=25,
        choices=RuleType.choices,
        db_index=True,
    )
    discount_type = models.CharField(
        max_length=15,
        choices=DiscountType.choices,
    )
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    min_order_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    max_discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    min_completed_orders = models.PositiveIntegerField(default=0)
    max_completed_orders = models.PositiveIntegerField(null=True, blank=True)
    total_usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_customer_limit = models.PositiveIntegerField(default=1)
    current_usage_count = models.PositiveIntegerField(default=0)
    valid_from = models.DateTimeField(db_index=True)
    valid_until = models.DateTimeField(db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_discounts",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "loyalty_discount"
        ordering = ["-is_active", "-created_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.rule_type})"


class CustomerDiscountUsage(models.Model):
    """Auditable ledger of discount reservations, redemptions, and releases per order."""

    class Status(models.TextChoices):
        APPLIED = "APPLIED", "Applied"
        REDEEMED = "REDEEMED", "Redeemed"
        RELEASED = "RELEASED", "Released"

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="discount_usages",
    )
    discount = models.ForeignKey(
        Discount,
        on_delete=models.PROTECT,
        related_name="usages",
    )
    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="discount_usage",
    )
    discount_amount_applied = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.APPLIED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "loyalty_customer_discount_usage"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["customer", "discount", "status"],
                name="idx_cust_disc_status",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.customer.full_name} - {self.discount.name} ({self.status})"


class RewardConfiguration(models.Model):
    """Singleton Admin configuration controlling reward point earning, conversion, caps, expiry, and stacking."""

    is_enabled = models.BooleanField(default=True)
    points_per_100_rupees = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("5.00"),
    )
    point_value_rupees = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("1.00"),
    )
    min_redemption_points = models.PositiveIntegerField(default=50)
    max_redemption_points_per_order = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=500,
    )
    reward_expiry_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=90,
    )
    allow_stacking_with_coupons = models.BooleanField(default=False)
    guest_conversion_title = models.CharField(
        max_length=160,
        default="🎉 Unlock Exclusive Benefits!",
    )
    guest_conversion_message = models.TextField(
        default="Order as a registered customer and enjoy special discounts on your next order!",
    )
    featured_conversion_discount = models.ForeignKey(
        Discount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="featured_in_reward_configs",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_reward_configs",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "loyalty_reward_config"

    @classmethod
    def get_active(cls) -> "RewardConfiguration":
        config = cls.objects.order_by("id").first()
        if config is None:
            config = cls.objects.create()
        return config


class RewardTransaction(models.Model):
    """Immutable auditable ledger of customer reward points earned, redeemed, released, and expired."""

    class TransactionType(models.TextChoices):
        EARNED = "EARNED", "Earned"
        REDEEMED = "REDEEMED", "Redeemed"
        RELEASED = "RELEASED", "Released"
        EXPIRED = "EXPIRED", "Expired"
        ADJUSTED = "ADJUSTED", "Adjusted"

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="reward_transactions",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reward_transactions",
    )
    invoice = models.ForeignKey(
        "billing.Invoice",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reward_transactions",
    )
    transaction_type = models.CharField(
        max_length=20,
        choices=TransactionType.choices,
        db_index=True,
    )
    points = models.PositiveIntegerField()
    points_delta = models.IntegerField()
    remaining_points = models.PositiveIntegerField(default=0)
    rupee_value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=100, unique=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_reward_transactions",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "loyalty_reward_transaction"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["customer", "transaction_type"],
                name="idx_reward_cust_type",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.customer.full_name} {self.transaction_type} {self.points_delta} pts"
