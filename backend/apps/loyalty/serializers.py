"""Serializers for customer OTP verification, loyalty profile, and Admin discounts."""

from decimal import Decimal

from rest_framework import serializers

from apps.orders.serializers import OrderItemInputSerializer

from .models import CustomerDiscountUsage, Discount, RewardConfiguration


class SendOTPSerializer(serializers.Serializer):
    """Input payload for requesting an OTP via SMS/console provider."""

    mobile_number = serializers.CharField(max_length=20)
    qr_token = serializers.CharField(max_length=64, required=False, allow_blank=True)


class VerifyOTPSerializer(serializers.Serializer):
    """Input payload for verifying OTP and loading/creating customer profile."""

    mobile_number = serializers.CharField(max_length=20)
    otp = serializers.CharField(max_length=10)
    full_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    qr_token = serializers.CharField(max_length=64, required=False, allow_blank=True)


class CustomerProfileUpdateSerializer(serializers.Serializer):
    """Input payload for verified customer name updates."""

    full_name = serializers.CharField(max_length=100)


class AdminDiscountSerializer(serializers.ModelSerializer):
    """Admin serializer for creating, editing, and inspecting loyalty/promotional discounts."""

    promo_code = serializers.CharField(
        max_length=30,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    created_by_name = serializers.SerializerMethodField()
    redeemed_count = serializers.SerializerMethodField()
    applied_count = serializers.SerializerMethodField()

    class Meta:
        model = Discount
        fields = (
            "id",
            "name",
            "promo_code",
            "description",
            "rule_type",
            "discount_type",
            "discount_value",
            "min_order_amount",
            "max_discount_amount",
            "min_completed_orders",
            "max_completed_orders",
            "total_usage_limit",
            "per_customer_limit",
            "current_usage_count",
            "applied_count",
            "redeemed_count",
            "valid_from",
            "valid_until",
            "is_active",
            "created_by_name",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "current_usage_count",
            "applied_count",
            "redeemed_count",
            "created_by_name",
            "created_at",
            "updated_at",
        )

    def get_created_by_name(self, obj) -> str | None:
        return obj.created_by.full_name if obj.created_by else None

    def get_redeemed_count(self, obj) -> int:
        return obj.usages.filter(status=CustomerDiscountUsage.Status.REDEEMED).count()

    def get_applied_count(self, obj) -> int:
        return obj.usages.filter(status=CustomerDiscountUsage.Status.APPLIED).count()

    def validate_promo_code(self, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            return None
        qs = Discount.objects.filter(promo_code__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A discount with this promo code already exists.")
        return cleaned

    def validate(self, attrs):
        discount_type = attrs.get(
            "discount_type",
            self.instance.discount_type if self.instance else Discount.DiscountType.PERCENTAGE,
        )
        discount_value = attrs.get(
            "discount_value",
            self.instance.discount_value if self.instance else Decimal("0.00"),
        )
        min_order_amount = attrs.get(
            "min_order_amount",
            self.instance.min_order_amount if self.instance else Decimal("0.00"),
        )
        max_discount_amount = attrs.get(
            "max_discount_amount",
            self.instance.max_discount_amount if self.instance else None,
        )
        valid_from = attrs.get("valid_from", self.instance.valid_from if self.instance else None)
        valid_until = attrs.get("valid_until", self.instance.valid_until if self.instance else None)
        per_customer_limit = attrs.get(
            "per_customer_limit",
            self.instance.per_customer_limit if self.instance else 1,
        )
        total_usage_limit = attrs.get(
            "total_usage_limit",
            self.instance.total_usage_limit if self.instance else None,
        )
        rule_type = attrs.get(
            "rule_type",
            self.instance.rule_type if self.instance else Discount.RuleType.PROMOTIONAL,
        )

        if discount_value is None or discount_value <= Decimal("0.00"):
            raise serializers.ValidationError({"discount_value": "Discount value must be greater than zero."})
        if discount_type == Discount.DiscountType.PERCENTAGE and discount_value > Decimal("100.00"):
            raise serializers.ValidationError({"discount_value": "Percentage discount cannot exceed 100%."})
        if min_order_amount is not None and min_order_amount < Decimal("0.00"):
            raise serializers.ValidationError({"min_order_amount": "Minimum subtotal cannot be negative."})
        if max_discount_amount is not None and max_discount_amount <= Decimal("0.00"):
            raise serializers.ValidationError({"max_discount_amount": "Maximum cap must be greater than zero."})
        if valid_from and valid_until and valid_until <= valid_from:
            raise serializers.ValidationError({"valid_until": "End date must be later than start date."})
        if per_customer_limit is not None and per_customer_limit < 1:
            raise serializers.ValidationError({"per_customer_limit": "Per-customer limit must be at least 1."})
        if total_usage_limit is not None and total_usage_limit < 1:
            raise serializers.ValidationError({"total_usage_limit": "Total usage limit must be at least 1."})

        if rule_type == Discount.RuleType.FIRST_ORDER:
            attrs["min_completed_orders"] = 0
            attrs["max_completed_orders"] = 0
        elif rule_type == Discount.RuleType.SECOND_ORDER:
            attrs["min_completed_orders"] = 1
            attrs["max_completed_orders"] = 1
        elif rule_type in (Discount.RuleType.REPEAT_ORDER, Discount.RuleType.PROMOTIONAL):
            default_min = 1 if rule_type == Discount.RuleType.REPEAT_ORDER else 0
            min_orders = attrs.get(
                "min_completed_orders",
                self.instance.min_completed_orders if self.instance else default_min,
            )
            cleaned_min = max(default_min, min_orders or 0)
            attrs["min_completed_orders"] = cleaned_min

            if "max_completed_orders" in attrs:
                max_orders = attrs["max_completed_orders"]
            elif self.instance and self.instance.rule_type == rule_type:
                max_orders = self.instance.max_completed_orders
            else:
                # Changing from FIRST_ORDER/SECOND_ORDER into REPEAT_ORDER/PROMOTIONAL clears old upper cap unless provided.
                max_orders = None

            if max_orders is not None and max_orders < cleaned_min:
                raise serializers.ValidationError(
                    {
                        "max_completed_orders": (
                            "Maximum completed orders must be greater than or equal to minimum completed orders."
                        )
                    }
                )
            attrs["max_completed_orders"] = max_orders

        return attrs


class AdminDiscountUsageSerializer(serializers.ModelSerializer):
    """Audit trail serializer for discount usage records."""

    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    customer_mobile = serializers.CharField(source="customer.mobile_number", read_only=True)
    discount_name = serializers.CharField(source="discount.name", read_only=True)
    discount_rule_type = serializers.CharField(source="discount.rule_type", read_only=True)
    order_number = serializers.CharField(source="order.order_number", read_only=True)
    order_status = serializers.CharField(source="order.status", read_only=True)
    table_number = serializers.CharField(source="order.table.table_number", read_only=True)

    class Meta:
        model = CustomerDiscountUsage
        fields = (
            "id",
            "customer",
            "customer_name",
            "customer_mobile",
            "discount",
            "discount_name",
            "discount_rule_type",
            "order",
            "order_number",
            "order_status",
            "table_number",
            "discount_amount_applied",
            "status",
            "created_at",
            "updated_at",
        )


class OrderDiscountPreviewSerializer(serializers.Serializer):
    """Validates cart items and optional single discount selection for server-side preview."""

    qr_token = serializers.CharField(max_length=64, required=False, allow_blank=True)
    discount_id = serializers.IntegerField(required=False, allow_null=True)
    promo_code = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)
    discount_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
    )
    skip_discount = serializers.BooleanField(required=False, default=False)
    redeem_points = serializers.IntegerField(min_value=0, required=False, default=0)
    items = OrderItemInputSerializer(many=True, min_length=1)


class RewardConfigurationSerializer(serializers.ModelSerializer):
    """Admin serializer for global reward points earning, conversion, caps, expiry, stacking & conversion promo."""

    updated_by_name = serializers.SerializerMethodField()
    featured_conversion_discount_name = serializers.SerializerMethodField()

    class Meta:
        model = RewardConfiguration
        fields = (
            "id",
            "is_enabled",
            "points_per_100_rupees",
            "point_value_rupees",
            "min_redemption_points",
            "max_redemption_points_per_order",
            "reward_expiry_days",
            "allow_stacking_with_coupons",
            "guest_conversion_title",
            "guest_conversion_message",
            "featured_conversion_discount",
            "featured_conversion_discount_name",
            "updated_by_name",
            "updated_at",
        )
        read_only_fields = ("id", "featured_conversion_discount_name", "updated_by_name", "updated_at")

    def get_updated_by_name(self, obj) -> str | None:
        return obj.updated_by.full_name if obj.updated_by else None

    def get_featured_conversion_discount_name(self, obj) -> str | None:
        return obj.featured_conversion_discount.name if obj.featured_conversion_discount else None

    def validate(self, attrs):
        points_per_100 = attrs.get(
            "points_per_100_rupees",
            self.instance.points_per_100_rupees if self.instance else Decimal("5.00"),
        )
        point_value = attrs.get(
            "point_value_rupees",
            self.instance.point_value_rupees if self.instance else Decimal("1.00"),
        )
        min_pts = attrs.get(
            "min_redemption_points",
            self.instance.min_redemption_points if self.instance else 50,
        )
        max_pts = attrs.get(
            "max_redemption_points_per_order",
            self.instance.max_redemption_points_per_order if self.instance else None,
        )
        expiry_days = attrs.get(
            "reward_expiry_days",
            self.instance.reward_expiry_days if self.instance else None,
        )

        if points_per_100 is None or points_per_100 < Decimal("0.00"):
            raise serializers.ValidationError(
                {"points_per_100_rupees": "Earning ratio cannot be negative."}
            )
        if point_value is None or point_value <= Decimal("0.00"):
            raise serializers.ValidationError(
                {"point_value_rupees": "Point-to-rupee conversion value must be greater than zero."}
            )
        if min_pts is not None and min_pts < 0:
            raise serializers.ValidationError(
                {"min_redemption_points": "Minimum redemption points cannot be negative."}
            )
        if max_pts is not None and min_pts is not None and max_pts < min_pts:
            raise serializers.ValidationError(
                {
                    "max_redemption_points_per_order": (
                        "Maximum redemption per order must be greater than or equal to minimum redemption."
                    )
                }
            )
        if expiry_days is not None and expiry_days < 1:
            raise serializers.ValidationError(
                {"reward_expiry_days": "Reward expiry must be at least 1 day (or leave blank for no expiry)."}
            )
        return attrs
