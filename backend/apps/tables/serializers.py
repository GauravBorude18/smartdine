"""Serializers for RestaurantTable management and customer guest sessions."""

from django.utils import timezone
from rest_framework import serializers

from .models import GuestSession, RestaurantTable


class RestaurantTableSerializer(serializers.ModelSerializer):
    """Serializer exposing table metadata, relative QR path, full QR URL, and QR image URL."""

    qr_path = serializers.ReadOnlyField()
    qr_url = serializers.ReadOnlyField()
    qr_code_image_url = serializers.SerializerMethodField()
    active_customer_name = serializers.SerializerMethodField()
    assigned_waiter_name = serializers.SerializerMethodField()
    assigned_waiter_username = serializers.SerializerMethodField()
    last_cleaned_by_name = serializers.SerializerMethodField()

    class Meta:
        model = RestaurantTable
        fields = (
            "id",
            "table_number",
            "capacity",
            "qr_token",
            "qr_path",
            "qr_url",
            "qr_code_image_url",
            "status",
            "cleaning_status",
            "assigned_waiter",
            "assigned_waiter_name",
            "assigned_waiter_username",
            "last_cleaned_by_name",
            "last_cleaned_at",
            "active_customer_name",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "qr_token",
            "qr_path",
            "qr_url",
            "qr_code_image_url",
            "assigned_waiter_name",
            "assigned_waiter_username",
            "last_cleaned_by_name",
            "last_cleaned_at",
            "active_customer_name",
            "created_at",
            "updated_at",
        )

    def get_assigned_waiter_name(self, obj) -> str | None:
        return obj.assigned_waiter.full_name if obj.assigned_waiter else None

    def get_assigned_waiter_username(self, obj) -> str | None:
        return obj.assigned_waiter.username if obj.assigned_waiter else None

    def get_last_cleaned_by_name(self, obj) -> str | None:
        return obj.last_cleaned_by.full_name if obj.last_cleaned_by else None

    def validate_assigned_waiter(self, value):
        if value is None:
            return None
        if not value.is_active or value.role != "WAITER":
            raise serializers.ValidationError("Only an active staff member with role WAITER can be assigned.")
        return value

    def get_qr_code_image_url(self, obj) -> str | None:
        if not obj.qr_code_image:
            return None
        request = self.context.get("request")
        url = obj.qr_code_image.url
        return request.build_absolute_uri(url) if request else url

    def get_active_customer_name(self, obj) -> str | None:
        """Return the current dining guest's name while the table session or open bill is active."""
        if not obj.is_active or obj.status == RestaurantTable.Status.INACTIVE:
            return None

        from apps.billing.models import Invoice
        from apps.orders.models import Order

        active_tokens = list(
            GuestSession.objects.filter(
                table=obj,
                is_active=True,
                expires_at__gt=timezone.now(),
            ).values_list("session_token", flat=True)
        )
        if not active_tokens:
            return None

        # Active order in the current table session not yet tied to a completed invoice
        active_order = (
            Order.objects.filter(
                table=obj,
                guest_session_token__in=active_tokens,
            )
            .exclude(status__in=[Order.Status.CANCELLED, Order.Status.REJECTED])
            .exclude(invoice__bill_status=Invoice.BillStatus.COMPLETED)
            .order_by("-created_at")
            .first()
        )
        if active_order and active_order.customer_name:
            return active_order.customer_name

        # Fallback: open unpaid invoice for the active session
        open_invoice = (
            Invoice.objects.filter(
                table=obj,
                guest_session_token__in=active_tokens,
                bill_status=Invoice.BillStatus.OPEN,
                outstanding_amount__gt=0,
            )
            .order_by("-created_at")
            .first()
        )
        if open_invoice and open_invoice.customer_name_snapshot:
            return open_invoice.customer_name_snapshot

        return None

    def validate_table_number(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Table number cannot be blank.")
        return cleaned

    def validate_capacity(self, value: int) -> int:
        if value < 1 or value > 50:
            raise serializers.ValidationError("Table capacity must be between 1 and 50.")
        return value

    def update(self, instance, validated_data):
        # Keep status and is_active synchronized when Admin activates/deactivates via PATCH.
        if "is_active" in validated_data and "status" not in validated_data:
            if not validated_data["is_active"]:
                validated_data["status"] = RestaurantTable.Status.INACTIVE
            elif instance.status == RestaurantTable.Status.INACTIVE:
                validated_data["status"] = RestaurantTable.Status.AVAILABLE
        elif "status" in validated_data and "is_active" not in validated_data:
            validated_data["is_active"] = validated_data["status"] != RestaurantTable.Status.INACTIVE

        table = super().update(instance, validated_data)
        if not table.is_active or table.status == RestaurantTable.Status.INACTIVE:
            table.guest_sessions.filter(is_active=True).update(is_active=False)
        return table
