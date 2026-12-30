"""Django Admin configuration for Order and OrderItem."""

from django.contrib import admin

from .models import Order, OrderItem, OrderItemResolution


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("item_name_snapshot", "unit_price_snapshot", "line_total")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("order_number", "table", "customer_name", "status", "subtotal", "net_amount", "created_at")
    list_filter = ("status", "table")
    search_fields = ("order_number", "customer_name", "table__table_number")
    inlines = [OrderItemInline]


@admin.register(OrderItemResolution)
class OrderItemResolutionAdmin(admin.ModelAdmin):
    list_display = (
        "order",
        "original_item_name",
        "reason_code",
        "decision",
        "replacement_item_name",
        "price_difference",
        "adjustment_status",
        "reported_at",
    )
    list_filter = ("decision", "adjustment_status", "reason_code")
    search_fields = ("order__order_number", "original_item_name", "replacement_item_name")
