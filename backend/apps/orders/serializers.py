"""Serializers for public customer menu, table session, and order CRUD."""

from rest_framework import serializers

from apps.menu.models import Category, MenuItem

from .models import Order, OrderItem, OrderItemResolution


class PublicCategorySerializer(serializers.ModelSerializer):
    """Public category representation for customer digital menu."""

    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ("id", "name", "description", "image_url", "display_order")

    def get_image_url(self, obj) -> str | None:
        if not obj.image:
            return None
        request = self.context.get("request")
        url = obj.image.url
        return request.build_absolute_uri(url) if request else url


class PublicMenuItemSerializer(serializers.ModelSerializer):
    """Public food item representation for customer digital menu."""

    category_name = serializers.CharField(source="category.name", read_only=True)
    image_url = serializers.SerializerMethodField()
    is_veg = serializers.BooleanField(read_only=True)

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "category",
            "category_name",
            "name",
            "description",
            "price",
            "food_type",
            "is_veg",
            "image_url",
            "is_available",
            "preparation_time",
            "display_order",
        )

    def get_image_url(self, obj) -> str | None:
        if not obj.image:
            return None
        request = self.context.get("request")
        url = obj.image.url
        return request.build_absolute_uri(url) if request else url


class OrderItemInputSerializer(serializers.Serializer):
    """Validates cart item payloads without accepting client-supplied prices."""

    menu_item_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=50)
    special_instructions = serializers.CharField(max_length=255, required=False, allow_blank=True)


class OrderCreateSerializer(serializers.Serializer):
    """Validates customer order submission payload."""

    qr_token = serializers.CharField(max_length=64)
    customer_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True)
    client_request_id = serializers.CharField(
        max_length=64,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    discount_id = serializers.IntegerField(required=False, allow_null=True)
    promo_code = serializers.CharField(
        max_length=30,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    discount_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
    )
    skip_discount = serializers.BooleanField(required=False, default=False)
    continue_as_guest = serializers.BooleanField(required=False, default=False)
    redeem_points = serializers.IntegerField(min_value=0, required=False, default=0)
    payment_mode = serializers.ChoiceField(
        choices=Order.PaymentMode.choices,
        required=False,
        default=Order.PaymentMode.AFTER_MEAL,
    )
    items = OrderItemInputSerializer(many=True, min_length=1)


class OrderUpdateSerializer(serializers.Serializer):
    """Validates customer edit payload on a PENDING order."""

    notes = serializers.CharField(max_length=500, required=False, allow_blank=True)
    items = OrderItemInputSerializer(many=True, min_length=1, required=False)


class OrderItemSerializer(serializers.ModelSerializer):
    """Read-only snapshot of an ordered line item with item-level availability and replacement fields."""

    reported_unavailable_by_name = serializers.SerializerMethodField()
    unavailable_reason_label = serializers.CharField(
        source="get_unavailable_reason_display", read_only=True
    )

    class Meta:
        model = OrderItem
        fields = (
            "id",
            "menu_item",
            "item_name_snapshot",
            "unit_price_snapshot",
            "quantity",
            "special_instructions",
            "line_total",
            "item_status",
            "unavailable_reason",
            "unavailable_reason_label",
            "unavailable_remarks",
            "reported_unavailable_by_name",
            "reported_unavailable_at",
            "customer_resolved_at",
            "replaced_from",
            "is_replacement",
            "price_difference",
        )

    def get_reported_unavailable_by_name(self, obj) -> str | None:
        return obj.reported_unavailable_by.full_name if obj.reported_unavailable_by else None


class OrderItemResolutionSerializer(serializers.ModelSerializer):
    """Audit serializer for unavailable item reports, customer decisions, and paid adjustments."""

    order_number = serializers.CharField(source="order.order_number", read_only=True)
    table_number = serializers.CharField(source="order.table.table_number", read_only=True)
    reported_by_name = serializers.SerializerMethodField()
    resolved_by_admin_name = serializers.SerializerMethodField()
    reason_label = serializers.CharField(source="get_reason_code_display", read_only=True)
    invoice_id = serializers.IntegerField(source="order.invoice_id", read_only=True, allow_null=True)
    invoice_number = serializers.SerializerMethodField()

    class Meta:
        model = OrderItemResolution
        fields = (
            "id",
            "order",
            "order_number",
            "table_number",
            "invoice_id",
            "invoice_number",
            "original_order_item",
            "replacement_order_item",
            "reported_by_name",
            "reason_code",
            "reason_label",
            "remarks",
            "reported_at",
            "original_item_name",
            "original_quantity",
            "original_unit_price",
            "original_line_total",
            "decision",
            "replacement_item_name",
            "replacement_quantity",
            "replacement_unit_price",
            "replacement_line_total",
            "price_difference",
            "customer_confirmed_by_name",
            "customer_confirmed_at",
            "adjustment_status",
            "adjustment_amount",
            "adjustment_notes",
            "resolved_by_admin_name",
            "resolved_at",
            "created_at",
            "updated_at",
        )

    def get_reported_by_name(self, obj) -> str | None:
        return obj.reported_by.full_name if obj.reported_by else None

    def get_resolved_by_admin_name(self, obj) -> str | None:
        return obj.resolved_by_admin.full_name if obj.resolved_by_admin else None

    def get_invoice_number(self, obj) -> str | None:
        return obj.order.invoice.invoice_number if obj.order.invoice else None


class CustomerOrderSerializer(serializers.ModelSerializer):
    """Customer-facing order representation with items, discount, resolutions, and invoice summary."""

    table_number = serializers.CharField(source="table.table_number", read_only=True)
    customer_id = serializers.IntegerField(source="customer.id", read_only=True, allow_null=True)
    applied_discount_name = serializers.SerializerMethodField()
    invoice_number = serializers.SerializerMethodField()
    invoice_payment_status = serializers.SerializerMethodField()
    invoice_bill_status = serializers.SerializerMethodField()
    invoice_grand_total = serializers.SerializerMethodField()
    invoice_paid_amount = serializers.SerializerMethodField()
    invoice_outstanding_amount = serializers.SerializerMethodField()
    prepaid_amount = serializers.SerializerMethodField()
    can_modify = serializers.BooleanField(source="can_customer_modify", read_only=True)
    has_unavailable_items = serializers.SerializerMethodField()
    served_by_name = serializers.SerializerMethodField()
    assigned_waiter_name = serializers.SerializerMethodField()
    items = OrderItemSerializer(many=True, read_only=True)
    item_resolutions = OrderItemResolutionSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "order_number",
            "table",
            "table_number",
            "assigned_waiter_name",
            "customer_id",
            "customer_name",
            "notes",
            "status",
            "payment_mode",
            "can_modify",
            "has_unavailable_items",
            "applied_discount",
            "applied_discount_name",
            "subtotal",
            "discount_amount",
            "points_redeemed",
            "points_discount_amount",
            "net_amount",
            "invoice",
            "invoice_number",
            "invoice_payment_status",
            "invoice_bill_status",
            "invoice_grand_total",
            "invoice_paid_amount",
            "invoice_outstanding_amount",
            "prepaid_amount",
            "items",
            "item_resolutions",
            "accepted_at",
            "served_by_name",
            "served_at",
            "rejected_at",
            "rejection_reason",
            "cancelled_at",
            "created_at",
            "updated_at",
        )

    def get_has_unavailable_items(self, obj) -> bool:
        return any(i.item_status == OrderItem.Status.UNAVAILABLE for i in obj.items.all())

    def get_applied_discount_name(self, obj) -> str | None:
        return obj.applied_discount.name if obj.applied_discount else None

    def get_served_by_name(self, obj) -> str | None:
        return obj.served_by.full_name if obj.served_by else None

    def get_assigned_waiter_name(self, obj) -> str | None:
        return obj.table.assigned_waiter.full_name if obj.table and obj.table.assigned_waiter else None

    def get_invoice_number(self, obj) -> str | None:
        return obj.invoice.invoice_number if obj.invoice else None

    def get_invoice_payment_status(self, obj) -> str | None:
        return obj.invoice.payment_status if obj.invoice else None

    def get_invoice_bill_status(self, obj) -> str | None:
        return obj.invoice.bill_status if obj.invoice else None

    def get_invoice_grand_total(self, obj) -> str | None:
        return str(obj.invoice.grand_total) if obj.invoice else None

    def get_invoice_paid_amount(self, obj) -> str | None:
        return str(obj.invoice.paid_amount) if obj.invoice else None

    def get_invoice_outstanding_amount(self, obj) -> str | None:
        return str(obj.invoice.outstanding_amount) if obj.invoice else None

    def get_prepaid_amount(self, obj) -> str:
        from decimal import Decimal
        from django.db.models import Sum

        total = (
            obj.order_time_payments.filter(status="PAID").aggregate(total=Sum("amount"))["total"]
            or Decimal("0.00")
        )
        return str(total.quantize(Decimal("0.01")))


class KitchenOrderStatusSerializer(serializers.Serializer):
    """Validates Kitchen Display status progression or mandatory rejection reason."""

    status = serializers.ChoiceField(
        choices=[
            Order.Status.ACCEPTED,
            Order.Status.REJECTED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.SERVED,
        ]
    )
    rejection_reason = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default="",
    )


class KitchenItemUnavailableSerializer(serializers.Serializer):
    """Validates kitchen item unavailability report payload."""

    reason_code = serializers.ChoiceField(choices=OrderItem.UnavailableReason.choices)
    remarks = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    mark_menu_unavailable = serializers.BooleanField(required=False, default=False)


class KitchenItemStatusSerializer(serializers.Serializer):
    """Validates single-item preparation progression (ACTIVE -> PREPARING -> READY)."""

    item_status = serializers.ChoiceField(
        choices=[OrderItem.Status.PREPARING, OrderItem.Status.READY]
    )


class CustomerItemReplaceSerializer(serializers.Serializer):
    """Validates customer item replacement selection (server fetches live MenuItem price)."""

    replacement_menu_item_id = serializers.IntegerField(min_value=1)


class AdminResolutionAcknowledgeSerializer(serializers.Serializer):
    """Validates Admin settlement/acknowledgement of an unavailable-item adjustment."""

    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    process_invoice_refund = serializers.BooleanField(required=False, default=False)


class KitchenOrderSerializer(serializers.ModelSerializer):
    """Kitchen display representation exposing table_number and customer_name without phone PII."""

    table_number = serializers.CharField(source="table.table_number", read_only=True)
    applied_discount_name = serializers.SerializerMethodField()
    accepted_by_name = serializers.SerializerMethodField()
    rejected_by_name = serializers.SerializerMethodField()
    served_by_name = serializers.SerializerMethodField()
    assigned_waiter_name = serializers.SerializerMethodField()
    has_unavailable_items = serializers.SerializerMethodField()
    items = OrderItemSerializer(many=True, read_only=True)
    item_resolutions = OrderItemResolutionSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "order_number",
            "table",
            "table_number",
            "assigned_waiter_name",
            "customer_name",
            "notes",
            "status",
            "has_unavailable_items",
            "applied_discount_name",
            "subtotal",
            "discount_amount",
            "points_redeemed",
            "points_discount_amount",
            "net_amount",
            "items",
            "item_resolutions",
            "accepted_by_name",
            "accepted_at",
            "served_by",
            "served_by_name",
            "served_at",
            "rejected_by_name",
            "rejected_at",
            "rejection_reason",
            "cancelled_at",
            "created_at",
            "updated_at",
        )

    def get_has_unavailable_items(self, obj) -> bool:
        return any(i.item_status == OrderItem.Status.UNAVAILABLE for i in obj.items.all())

    def get_applied_discount_name(self, obj) -> str | None:
        return obj.applied_discount.name if obj.applied_discount else None

    def get_served_by_name(self, obj) -> str | None:
        return obj.served_by.full_name if obj.served_by else None

    def get_assigned_waiter_name(self, obj) -> str | None:
        return obj.table.assigned_waiter.full_name if obj.table and obj.table.assigned_waiter else None

    def get_accepted_by_name(self, obj) -> str | None:
        return obj.accepted_by.full_name if obj.accepted_by else None

    def get_rejected_by_name(self, obj) -> str | None:
        return obj.rejected_by.full_name if obj.rejected_by else None

    def get_served_by_name(self, obj) -> str | None:
        return obj.served_by.full_name if obj.served_by else None

    def get_assigned_waiter_name(self, obj) -> str | None:
        return obj.table.assigned_waiter.full_name if obj.table and obj.table.assigned_waiter else None


class AdminOrderSerializer(KitchenOrderSerializer):
    """Admin oversight serializer including customer mobile for order monitoring."""

    customer_mobile = serializers.SerializerMethodField()

    class Meta(KitchenOrderSerializer.Meta):
        fields = KitchenOrderSerializer.Meta.fields + ("customer_mobile",)

    def get_customer_mobile(self, obj) -> str | None:
        return obj.customer.mobile_number if obj.customer else None
