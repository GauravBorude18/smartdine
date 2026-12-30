"""Django Admin configuration for loyalty customers, verification logs, and discounts."""

from django.contrib import admin

from .models import (
    Customer,
    CustomerDiscountUsage,
    CustomerNameAudit,
    CustomerPhoneVerification,
    Discount,
)


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("full_name", "mobile_number", "is_phone_verified", "last_visit_at", "created_at")
    search_fields = ("full_name", "mobile_number")


@admin.register(CustomerNameAudit)
class CustomerNameAuditAdmin(admin.ModelAdmin):
    list_display = ("customer", "old_name", "new_name", "changed_at")


@admin.register(CustomerPhoneVerification)
class CustomerPhoneVerificationAdmin(admin.ModelAdmin):
    list_display = ("mobile_number", "attempts", "is_verified", "expires_at", "created_at")
    list_filter = ("is_verified",)


@admin.register(Discount)
class DiscountAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "rule_type",
        "discount_type",
        "discount_value",
        "min_order_amount",
        "current_usage_count",
        "is_active",
        "valid_until",
    )
    list_filter = ("rule_type", "discount_type", "is_active")
    search_fields = ("name", "promo_code")


@admin.register(CustomerDiscountUsage)
class CustomerDiscountUsageAdmin(admin.ModelAdmin):
    list_display = ("customer", "discount", "order", "discount_amount_applied", "status", "created_at")
    list_filter = ("status",)
