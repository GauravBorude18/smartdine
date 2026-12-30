"""Atomic order creation, pre-acceptance editing, and cancellation services."""

import secrets
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.billing.models import Payment, RestaurantSetting
from apps.billing.services import (
    calculate_orders_gst_summary,
    ensure_invoice_for_served_order,
    record_admin_refund,
)
from apps.loyalty.discount_service import (
    evaluate_discounts_for_subtotal,
    mark_order_discount_redeemed,
    release_order_discount,
    reserve_order_discount,
    sync_order_discount_on_edit,
)
from apps.loyalty.models import Customer
from apps.loyalty.rewards_service import (
    evaluate_points_redemption,
    reconcile_order_points_on_subtotal_change,
    redeem_points_for_order,
    release_points_for_order,
)
from apps.menu.models import MenuItem
from apps.realtime.broadcast import broadcast_order_event
from apps.tables.models import RestaurantTable

from .models import Order, OrderItem, OrderItemResolution


class DuplicateOrderError(APIException):
    """Raised when the same client_request_id is submitted twice in a session."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Duplicate order submission detected."
    default_code = "duplicate_order"


def _generate_order_number() -> str:
    stamp = timezone.localtime().strftime("%Y%m%d")
    suffix = secrets.token_hex(3).upper()
    return f"ORD-{stamp}-{suffix}"


def _build_validated_order_items(items_data: list[dict]) -> tuple[list[OrderItem], Decimal]:
    if not items_data:
        raise ValidationError({"items": "Order must contain at least one item."})

    item_ids = [entry["menu_item_id"] for entry in items_data]
    menu_map = {
        item.id: item
        for item in MenuItem.objects.select_related("category").filter(id__in=item_ids)
    }

    order_items = []
    subtotal = Decimal("0.00")

    for entry in items_data:
        menu_item_id = entry["menu_item_id"]
        quantity = int(entry["quantity"])
        instructions = (entry.get("special_instructions") or "").strip()

        if quantity < 1 or quantity > 50:
            raise ValidationError({"items": "Item quantity must be between 1 and 50."})

        menu_item = menu_map.get(menu_item_id)
        if not menu_item or not menu_item.is_active or not menu_item.category.is_active:
            raise ValidationError({"items": f"Menu item #{menu_item_id} is not available."})
        if not menu_item.is_available:
            raise ValidationError({"items": f"'{menu_item.name}' is currently unavailable."})

        line_total = (menu_item.price * quantity).quantize(Decimal("0.01"))
        subtotal += line_total
        order_items.append(
            OrderItem(
                menu_item=menu_item,
                item_name_snapshot=menu_item.name,
                unit_price_snapshot=menu_item.price,
                quantity=quantity,
                special_instructions=instructions,
                line_total=line_total,
            )
        )

    return order_items, subtotal


@transaction.atomic
def create_customer_order(
    *,
    table: RestaurantTable,
    guest_session_token: str,
    customer: Customer | None = None,
    customer_name: str = "",
    items_data: list[dict],
    notes: str = "",
    client_request_id: str | None = None,
    discount_id: int | None = None,
    promo_code: str | None = None,
    discount_ids: list | None = None,
    skip_discount: bool = False,
    redeem_points: int = 0,
    payment_mode: str = Order.PaymentMode.AFTER_MEAL,
) -> Order:
    """Validate availability, prevent duplicates, evaluate discount, snapshot prices, and create PENDING order."""
    if not table.is_active or table.status == RestaurantTable.Status.INACTIVE:
        raise ValidationError({"qr_token": "This table is currently inactive."})

    if customer is not None and not customer.is_phone_verified:
        raise ValidationError({"customer": "Verified customer profile is required."})

    clean_request_id = (client_request_id or "").strip() or None
    if clean_request_id:
        existing = Order.objects.filter(
            guest_session_token=guest_session_token,
            client_request_id=clean_request_id,
        ).first()
        if existing:
            raise DuplicateOrderError(
                detail={
                    "detail": f"Duplicate order submission detected (already placed as {existing.order_number}).",
                    "order_number": existing.order_number,
                    "order_id": existing.id,
                }
            )

    order_items, subtotal = _build_validated_order_items(items_data)

    if customer is not None:
        discount_eval = evaluate_discounts_for_subtotal(
            customer=customer,
            subtotal=subtotal,
            discount_id=discount_id,
            promo_code=promo_code,
            discount_ids=discount_ids,
            skip_discount=skip_discount,
            lock_selected=True,
        )
        applied_discount = discount_eval["applied_discount_obj"]
        discount_amount = discount_eval["applied_savings_decimal"]

        available_after_coupon = max(Decimal("0.00"), subtotal - discount_amount).quantize(Decimal("0.01"))
        points_to_redeem, points_discount_amount = evaluate_points_redemption(
            customer=customer,
            available_after_coupon=available_after_coupon,
            redeem_points=redeem_points,
            has_applied_discount=bool(applied_discount and discount_amount > Decimal("0.00")),
        )
        resolved_customer_name = customer.full_name
    else:
        if discount_id is not None or (promo_code or "").strip() or discount_ids or int(redeem_points or 0) > 0:
            raise ValidationError(
                {"detail": "Login with Mobile OTP is required to apply loyalty discounts, coupons, or reward points."}
            )
        applied_discount = None
        discount_amount = Decimal("0.00")
        points_to_redeem = 0
        points_discount_amount = Decimal("0.00")
        resolved_customer_name = (customer_name or "").strip()[:100] or "Guest"

    net_amount = max(
        Decimal("0.00"),
        subtotal - discount_amount - points_discount_amount,
    ).quantize(Decimal("0.01"))

    try:
        with transaction.atomic():
            order = Order.objects.create(
                order_number=_generate_order_number(),
                table=table,
                customer=customer,
                applied_discount=applied_discount,
                payment_mode=payment_mode,
                guest_session_token=guest_session_token,
                client_request_id=clean_request_id,
                customer_name=resolved_customer_name,
                notes=notes.strip(),
                status=Order.Status.PENDING,
                subtotal=subtotal,
                discount_amount=discount_amount,
                points_redeemed=points_to_redeem,
                points_discount_amount=points_discount_amount,
                net_amount=net_amount,
            )
    except IntegrityError as exc:
        if clean_request_id:
            existing = Order.objects.filter(
                guest_session_token=guest_session_token,
                client_request_id=clean_request_id,
            ).first()
            if existing:
                raise DuplicateOrderError(
                    detail={
                        "detail": f"Duplicate order submission detected (already placed as {existing.order_number}).",
                        "order_number": existing.order_number,
                        "order_id": existing.id,
                    }
                ) from exc
        raise

    for oi in order_items:
        oi.order = order
    OrderItem.objects.bulk_create(order_items)

    if applied_discount and discount_amount > Decimal("0.00"):
        reserve_order_discount(
            order=order,
            customer=customer,
            discount=applied_discount,
            discount_amount=discount_amount,
        )

    if points_to_redeem > 0:
        redeem_points_for_order(
            order=order,
            customer=customer,
            redeem_points=points_to_redeem,
            rupee_value=points_discount_amount,
        )

    if table.status == RestaurantTable.Status.AVAILABLE:
        table.status = RestaurantTable.Status.OCCUPIED
        table.cleaning_status = RestaurantTable.CleaningStatus.NONE
        table.save(update_fields=["status", "cleaning_status", "updated_at"])

    broadcast_order_event(
        order,
        "ORDER_CREATED",
        f"New order {order.order_number} placed on Table {table.table_number}.",
    )
    return order


ALLOWED_KITCHEN_TRANSITIONS = {
    Order.Status.PENDING: {Order.Status.ACCEPTED, Order.Status.REJECTED},
    Order.Status.ACCEPTED: {Order.Status.PREPARING},
    Order.Status.PREPARING: {Order.Status.READY},
    Order.Status.READY: {Order.Status.SERVED},
}


def _assert_order_editable(order: Order) -> None:
    """Ensure order is still PENDING before allowing customer edit or cancellation."""
    if order.status == Order.Status.CANCELLED:
        raise ValidationError({"detail": "Order is already cancelled and cannot be modified."})
    if order.status == Order.Status.REJECTED:
        raise ValidationError({"detail": "Order was rejected by the kitchen and cannot be modified."})
    if order.status != Order.Status.PENDING:
        raise ValidationError(
            {"detail": "Order is already accepted by the kitchen. Please contact restaurant staff."}
        )


@transaction.atomic
def update_pending_customer_order(
    *,
    order_id: int,
    guest_session_token: str,
    table_id: int | None = None,
    items_data: list[dict] | None = None,
    notes: str | None = None,
) -> Order:
    """Edit items or notes for a PENDING order owned by the requesting guest session."""
    order = Order.objects.select_for_update().select_related("table", "customer").filter(pk=order_id).first()
    if not order:
        raise ValidationError({"detail": "Order not found."})
    if order.guest_session_token != guest_session_token or (
        table_id is not None and order.table_id != table_id
    ):
        raise PermissionDenied("You are not authorized to modify this order.")
    _assert_order_editable(order)

    if items_data is not None:
        new_items, new_subtotal = _build_validated_order_items(items_data)
        order.items.all().delete()
        for oi in new_items:
            oi.order = order
        OrderItem.objects.bulk_create(new_items)
        order.subtotal = new_subtotal
        sync_order_discount_on_edit(
            order=order,
            customer=order.customer,
            new_subtotal=new_subtotal,
        )
        reconcile_order_points_on_subtotal_change(order)

    if notes is not None:
        order.notes = notes.strip()

    order.save(
        update_fields=[
            "applied_discount",
            "subtotal",
            "discount_amount",
            "points_redeemed",
            "points_discount_amount",
            "net_amount",
            "notes",
            "updated_at",
        ]
    )
    return order


@transaction.atomic
def cancel_pending_customer_order(
    *,
    order_id: int,
    guest_session_token: str,
    table_id: int | None = None,
) -> Order:
    """Cancel a PENDING order owned by the requesting guest session without deleting the record."""
    order = Order.objects.select_for_update().filter(pk=order_id).first()
    if not order:
        raise ValidationError({"detail": "Order not found."})
    if order.guest_session_token != guest_session_token or (
        table_id is not None and order.table_id != table_id
    ):
        raise PermissionDenied("You are not authorized to cancel this order.")
    _assert_order_editable(order)

    order.status = Order.Status.CANCELLED
    order.cancelled_at = timezone.now()
    release_order_discount(order)
    release_points_for_order(order, reason="Customer cancelled PENDING order")
    order.points_redeemed = 0
    order.points_discount_amount = Decimal("0.00")
    order.save(update_fields=["status", "cancelled_at", "points_redeemed", "points_discount_amount", "updated_at"])
    return order


@transaction.atomic
def transition_kitchen_order_status(
    *,
    order_id: int,
    target_status: str,
    staff_user,
    rejection_reason: str = "",
) -> Order:
    """Atomically advance or reject an order from Kitchen Display using row locking."""
    order = (
        Order.objects.select_for_update()
        .select_related("table", "accepted_by", "rejected_by")
        .prefetch_related("items")
        .filter(pk=order_id)
        .first()
    )
    if not order:
        raise NotFound("Order not found.")

    if order.status == target_status:
        raise ValidationError({"detail": f"Order is already {order.status}."})

    allowed_targets = ALLOWED_KITCHEN_TRANSITIONS.get(order.status, set())
    if target_status not in allowed_targets:
        raise ValidationError(
            {"detail": f"Invalid status transition from {order.status} to {target_status}."}
        )

    now = timezone.now()
    update_fields = ["status", "updated_at"]
    items = list(order.items.select_for_update().all())

    if target_status == Order.Status.ACCEPTED:
        has_actionable_item = any(
            oi.item_status not in (OrderItem.Status.CANCELLED, OrderItem.Status.REPLACED)
            for oi in items
        )
        if not has_actionable_item:
            raise ValidationError({"detail": "Cannot accept an order with no remaining active items."})
        order.status = Order.Status.ACCEPTED
        order.accepted_by = staff_user
        order.accepted_at = now
        update_fields.extend(["accepted_by", "accepted_at"])
        mark_order_discount_redeemed(order)
    elif target_status == Order.Status.REJECTED:
        clean_reason = (rejection_reason or "").strip()
        if not clean_reason:
            raise ValidationError(
                {"rejection_reason": "A mandatory rejection reason is required to reject an order."}
            )
        order.status = Order.Status.REJECTED
        order.rejected_by = staff_user
        order.rejected_at = now
        order.rejection_reason = clean_reason
        update_fields.extend(["rejected_by", "rejected_at", "rejection_reason"])
        release_order_discount(order)
        release_points_for_order(order, reason="Kitchen rejected order")
        order.points_redeemed = 0
        order.points_discount_amount = Decimal("0.00")
        update_fields.extend(["points_redeemed", "points_discount_amount"])
    elif target_status == Order.Status.PREPARING:
        active_items = [oi for oi in items if oi.item_status == OrderItem.Status.ACTIVE]
        unavailable_only = [
            oi for oi in items if oi.item_status == OrderItem.Status.UNAVAILABLE
        ]
        if not active_items and unavailable_only:
            raise ValidationError(
                {"detail": "Waiting for customer decision on unavailable items before preparation."}
            )
        order.status = target_status
        for oi in active_items:
            oi.item_status = OrderItem.Status.PREPARING
            oi.save(update_fields=["item_status"])
    elif target_status == Order.Status.READY:
        prep_items = [oi for oi in items if oi.item_status == OrderItem.Status.PREPARING]
        order.status = target_status
        for oi in prep_items:
            oi.item_status = OrderItem.Status.READY
            oi.save(update_fields=["item_status"])
    elif target_status == Order.Status.SERVED:
        unresolved_unavailable = [
            oi for oi in items if oi.item_status == OrderItem.Status.UNAVAILABLE
        ]
        if unresolved_unavailable:
            raise ValidationError(
                {
                    "detail": (
                        "Cannot mark order SERVED while unavailable items are still awaiting "
                        "customer Cancel/Replace confirmation."
                    )
                }
            )
        pending_items = [
            oi
            for oi in items
            if oi.item_status in (OrderItem.Status.ACTIVE, OrderItem.Status.PREPARING)
        ]
        if pending_items:
            raise ValidationError(
                {
                    "detail": (
                        "Cannot mark order SERVED while replacement or active items are still "
                        "being prepared. Mark all remaining items Ready first."
                    )
                }
            )
        ready_items = [oi for oi in items if oi.item_status == OrderItem.Status.READY]
        if not ready_items:
            raise ValidationError({"detail": "No ready items left to mark served."})
        order.status = target_status
        order.served_by = staff_user
        order.served_at = now
        update_fields.extend(["served_by", "served_at"])
        for oi in ready_items:
            oi.item_status = OrderItem.Status.SERVED
            oi.save(update_fields=["item_status"])
    else:
        order.status = target_status

    order.save(update_fields=update_fields)
    if target_status == Order.Status.SERVED:
        ensure_invoice_for_served_order(order)
    broadcast_order_event(
        order,
        f"ORDER_{target_status}",
        f"Order {order.order_number} (Table {order.table.table_number}) is {target_status}.",
    )
    return order


ALLOWED_KITCHEN_ITEM_TRANSITIONS = {
    OrderItem.Status.ACTIVE: OrderItem.Status.PREPARING,
    OrderItem.Status.PREPARING: OrderItem.Status.READY,
}


@transaction.atomic
def transition_kitchen_order_item_status(*, item_id: int, target_status: str, staff_user) -> Order:
    """Allow Kitchen to progress an individual active/replacement item (ACTIVE -> PREPARING -> READY)."""
    order_item = (
        OrderItem.objects.select_for_update()
        .select_related("order")
        .filter(pk=item_id)
        .first()
    )
    if not order_item:
        raise NotFound("Order item not found.")

    order = Order.objects.select_for_update().get(pk=order_item.order_id)
    if order.status in (Order.Status.PENDING, Order.Status.CANCELLED, Order.Status.REJECTED, Order.Status.SERVED):
        raise ValidationError(
            {"detail": f"Individual item preparation cannot be updated while order is {order.status}."}
        )

    expected_next = ALLOWED_KITCHEN_ITEM_TRANSITIONS.get(order_item.item_status)
    if target_status != expected_next:
        raise ValidationError(
            {"detail": f"Invalid item status transition from {order_item.item_status} to {target_status}."}
        )

    order_item.item_status = target_status
    order_item.save(update_fields=["item_status"])
    return order


@transaction.atomic
def mark_kitchen_order_item_unavailable(
    *,
    item_id: int,
    reason_code: str,
    remarks: str = "",
    staff_user,
    mark_menu_unavailable: bool = False,
) -> Order:
    """Report a specific order item unavailable before it reaches PREPARING or SERVED."""
    order_item = (
        OrderItem.objects.select_for_update()
        .select_related("order", "menu_item")
        .filter(pk=item_id)
        .first()
    )
    if not order_item:
        raise NotFound("Order item not found.")

    order = Order.objects.select_for_update().get(pk=order_item.order_id)
    if order.status in (Order.Status.SERVED, Order.Status.CANCELLED, Order.Status.REJECTED):
        raise ValidationError(
            {"detail": f"Cannot mark items unavailable for an order that is {order.status}."}
        )

    if order_item.item_status != OrderItem.Status.ACTIVE:
        raise ValidationError(
            {
                "detail": (
                    f"Cannot mark '{order_item.item_name_snapshot}' unavailable because it is already "
                    f"{order_item.item_status}."
                )
            }
        )

    if reason_code not in OrderItem.UnavailableReason.values:
        raise ValidationError({"reason_code": "Invalid unavailability reason."})

    clean_remarks = (remarks or "").strip()
    if reason_code == OrderItem.UnavailableReason.OTHER and not clean_remarks:
        raise ValidationError(
            {"remarks": "Remarks are mandatory when reason is 'Other'."}
        )

    now = timezone.now()
    order_item.item_status = OrderItem.Status.UNAVAILABLE
    order_item.unavailable_reason = reason_code
    order_item.unavailable_remarks = clean_remarks
    order_item.reported_unavailable_by = staff_user
    order_item.reported_unavailable_at = now
    order_item.save(
        update_fields=[
            "item_status",
            "unavailable_reason",
            "unavailable_remarks",
            "reported_unavailable_by",
            "reported_unavailable_at",
        ]
    )

    OrderItemResolution.objects.create(
        order=order,
        original_order_item=order_item,
        reported_by=staff_user,
        reason_code=reason_code,
        remarks=clean_remarks,
        original_item_name=order_item.item_name_snapshot,
        original_quantity=order_item.quantity,
        original_unit_price=order_item.unit_price_snapshot,
        original_line_total=order_item.line_total,
        decision=OrderItemResolution.Decision.PENDING,
    )

    if mark_menu_unavailable and order_item.menu_item_id:
        menu_item = MenuItem.objects.select_for_update().filter(pk=order_item.menu_item_id).first()
        if menu_item and menu_item.is_available:
            menu_item.is_available = False
            menu_item.save(update_fields=["is_available", "updated_at"])

    return order


def _get_net_prepaid_for_order(order: Order) -> Decimal:
    """Compute verified paid minus refunded amounts tied directly to an order or its invoice."""
    if order.invoice_id:
        return order.invoice.paid_amount
    paid = (
        Payment.objects.filter(order=order, status=Payment.Status.PAID).aggregate(
            total=Sum("amount")
        )["total"]
        or Decimal("0.00")
    )
    refunded = (
        Payment.objects.filter(order=order, status=Payment.Status.REFUNDED).aggregate(
            total=Sum("amount")
        )["total"]
        or Decimal("0.00")
    )
    return max(Decimal("0.00"), paid - refunded).quantize(Decimal("0.01"))


def _recalculate_order_and_billing_after_item_change(
    *,
    order: Order,
    resolution: OrderItemResolution,
    now,
) -> None:
    """Recalculate order subtotal, loyalty discount, GST payable, and paid adjustment flags."""
    remaining_items = list(
        order.items.select_for_update()
        .exclude(
            item_status__in=[
                OrderItem.Status.CANCELLED,
                OrderItem.Status.REPLACED,
            ]
        )
        .order_by("id")
    )
    new_subtotal = sum((oi.line_total for oi in remaining_items), Decimal("0.00")).quantize(
        Decimal("0.01")
    )

    if not remaining_items:
        order.subtotal = Decimal("0.00")
        order.discount_amount = Decimal("0.00")
        order.points_redeemed = 0
        order.points_discount_amount = Decimal("0.00")
        order.net_amount = Decimal("0.00")
        order.applied_discount = None
        order.status = Order.Status.CANCELLED
        order.cancelled_at = now
        release_order_discount(order)
        release_points_for_order(order, reason="All items unavailable/cancelled")
        order.save(
            update_fields=[
                "applied_discount",
                "subtotal",
                "discount_amount",
                "points_redeemed",
                "points_discount_amount",
                "net_amount",
                "status",
                "cancelled_at",
                "updated_at",
            ]
        )
        new_gst_payable = Decimal("0.00")
    else:
        order.subtotal = new_subtotal
        sync_order_discount_on_edit(
            order=order,
            customer=order.customer,
            new_subtotal=new_subtotal,
        )
        reconcile_order_points_on_subtotal_change(order)
        order.save(
            update_fields=[
                "applied_discount",
                "subtotal",
                "discount_amount",
                "points_redeemed",
                "points_discount_amount",
                "net_amount",
                "updated_at",
            ]
        )
        setting = RestaurantSetting.get_active()
        calc = calculate_orders_gst_summary([order], setting)
        new_gst_payable = calc["grand_total"]

    net_paid = _get_net_prepaid_for_order(order)
    if net_paid > new_gst_payable:
        excess = (net_paid - new_gst_payable).quantize(Decimal("0.01"))
        resolution.adjustment_status = OrderItemResolution.AdjustmentStatus.REFUND_PENDING
        resolution.adjustment_amount = excess
        resolution.adjustment_notes = (
            f"Already paid ₹{net_paid}; updated bill is ₹{new_gst_payable}. "
            f"Admin review required for ₹{excess} refund/adjustment."
        )
    elif resolution.price_difference > Decimal("0.00"):
        resolution.adjustment_status = OrderItemResolution.AdjustmentStatus.ADDITIONAL_DUE
        resolution.adjustment_amount = resolution.price_difference
        resolution.adjustment_notes = (
            f"Higher-price replacement adds ₹{resolution.price_difference} before GST."
        )
    else:
        resolution.adjustment_status = OrderItemResolution.AdjustmentStatus.NONE
        resolution.adjustment_amount = Decimal("0.00")
        resolution.adjustment_notes = ""


@transaction.atomic
def cancel_unavailable_order_item(
    *,
    order_id: int,
    item_id: int,
    guest_session_token: str,
    table_id: int | None = None,
) -> tuple[Order, OrderItemResolution]:
    """Customer Option A: Cancel an unavailable item, preserve other items, and recalculate order/billing."""
    order = (
        Order.objects.select_for_update()
        .select_related("table", "customer", "invoice")
        .filter(pk=order_id)
        .first()
    )
    if not order:
        raise NotFound("Order not found.")
    if order.guest_session_token != guest_session_token or (
        table_id is not None and order.table_id != table_id
    ):
        raise PermissionDenied("You are not authorized to modify this order.")

    order_item = (
        OrderItem.objects.select_for_update()
        .filter(pk=item_id, order=order)
        .first()
    )
    if not order_item:
        raise NotFound("Order item not found.")

    if order_item.item_status != OrderItem.Status.UNAVAILABLE:
        raise ValidationError(
            {"detail": f"Item '{order_item.item_name_snapshot}' cannot be cancelled (status: {order_item.item_status})."}
        )

    resolution = (
        OrderItemResolution.objects.select_for_update()
        .filter(
            order=order,
            original_order_item=order_item,
            decision=OrderItemResolution.Decision.PENDING,
        )
        .order_by("-created_at")
        .first()
    )
    if not resolution:
        raise ValidationError({"detail": "This unavailable item decision was already finalized."})

    now = timezone.now()
    order_item.item_status = OrderItem.Status.CANCELLED
    order_item.customer_resolved_at = now
    order_item.save(update_fields=["item_status", "customer_resolved_at"])

    resolution.decision = OrderItemResolution.Decision.CANCELLED
    resolution.price_difference = (-order_item.line_total).quantize(Decimal("0.01"))
    resolution.customer_confirmed_by_name = order.customer_name or (
        order.customer.full_name if order.customer else ""
    )
    resolution.customer_confirmed_at = now

    _recalculate_order_and_billing_after_item_change(
        order=order,
        resolution=resolution,
        now=now,
    )
    resolution.save()
    return order, resolution


@transaction.atomic
def replace_unavailable_order_item(
    *,
    order_id: int,
    item_id: int,
    replacement_menu_item_id: int,
    guest_session_token: str,
    table_id: int | None = None,
) -> tuple[Order, OrderItemResolution]:
    """Customer Option B: Replace an unavailable item with an available menu item using live DB price."""
    order = (
        Order.objects.select_for_update()
        .select_related("table", "customer", "invoice")
        .filter(pk=order_id)
        .first()
    )
    if not order:
        raise NotFound("Order not found.")
    if order.guest_session_token != guest_session_token or (
        table_id is not None and order.table_id != table_id
    ):
        raise PermissionDenied("You are not authorized to modify this order.")

    order_item = (
        OrderItem.objects.select_for_update()
        .filter(pk=item_id, order=order)
        .first()
    )
    if not order_item:
        raise NotFound("Order item not found.")

    if order_item.item_status != OrderItem.Status.UNAVAILABLE:
        raise ValidationError(
            {"detail": f"Item '{order_item.item_name_snapshot}' cannot be replaced (status: {order_item.item_status})."}
        )

    resolution = (
        OrderItemResolution.objects.select_for_update()
        .filter(
            order=order,
            original_order_item=order_item,
            decision=OrderItemResolution.Decision.PENDING,
        )
        .order_by("-created_at")
        .first()
    )
    if not resolution:
        raise ValidationError({"detail": "This unavailable item decision was already finalized."})

    replacement_menu = (
        MenuItem.objects.select_for_update()
        .select_related("category")
        .filter(pk=replacement_menu_item_id)
        .first()
    )
    if (
        not replacement_menu
        or not replacement_menu.is_active
        or not replacement_menu.category.is_active
        or not replacement_menu.is_available
    ):
        raise ValidationError(
            {
                "replacement_menu_item_id": (
                    "The selected replacement item is no longer available. "
                    "Please choose another available item."
                )
            }
        )

    now = timezone.now()
    qty = order_item.quantity
    new_unit_price = Decimal(replacement_menu.price).quantize(Decimal("0.01"))
    new_line_total = (new_unit_price * qty).quantize(Decimal("0.01"))
    diff = (new_line_total - order_item.line_total).quantize(Decimal("0.01"))

    replacement_order_item = OrderItem.objects.create(
        order=order,
        menu_item=replacement_menu,
        item_name_snapshot=replacement_menu.name,
        unit_price_snapshot=new_unit_price,
        quantity=qty,
        special_instructions=order_item.special_instructions,
        line_total=new_line_total,
        item_status=OrderItem.Status.ACTIVE,
        replaced_from=order_item,
        is_replacement=True,
        price_difference=diff,
        customer_resolved_at=now,
    )

    order_item.item_status = OrderItem.Status.REPLACED
    order_item.customer_resolved_at = now
    order_item.save(update_fields=["item_status", "customer_resolved_at"])

    resolution.decision = OrderItemResolution.Decision.REPLACED
    resolution.replacement_order_item = replacement_order_item
    resolution.replacement_item_name = replacement_menu.name
    resolution.replacement_quantity = qty
    resolution.replacement_unit_price = new_unit_price
    resolution.replacement_line_total = new_line_total
    resolution.price_difference = diff
    resolution.customer_confirmed_by_name = order.customer_name or (
        order.customer.full_name if order.customer else ""
    )
    resolution.customer_confirmed_at = now

    _recalculate_order_and_billing_after_item_change(
        order=order,
        resolution=resolution,
        now=now,
    )
    resolution.save()
    return order, resolution


@transaction.atomic
def acknowledge_admin_item_resolution(
    *,
    resolution_id: int,
    admin_user,
    notes: str = "",
    process_invoice_refund: bool = False,
) -> OrderItemResolution:
    """Admin review & settlement of REFUND_PENDING item adjustments without mutating paid gateways directly."""
    resolution = (
        OrderItemResolution.objects.select_for_update()
        .select_related("order", "order__invoice")
        .filter(pk=resolution_id)
        .first()
    )
    if not resolution:
        raise NotFound("Item resolution record not found.")

    if resolution.adjustment_status != OrderItemResolution.AdjustmentStatus.REFUND_PENDING:
        raise ValidationError(
            {"detail": f"Adjustment status is {resolution.adjustment_status}, not REFUND_PENDING."}
        )

    clean_notes = (notes or "").strip() or "Verified refund/adjustment settled by Admin."
    if process_invoice_refund and resolution.order.invoice_id:
        record_admin_refund(
            invoice_id=resolution.order.invoice_id,
            amount=resolution.adjustment_amount,
            admin_user=admin_user,
            remarks=clean_notes,
        )
        resolution.refresh_from_db()
        return resolution

    resolution.adjustment_status = OrderItemResolution.AdjustmentStatus.SETTLED
    resolution.resolved_by_admin = admin_user
    resolution.resolved_at = timezone.now()
    resolution.adjustment_notes = clean_notes[:255]
    resolution.save(
        update_fields=[
            "adjustment_status",
            "resolved_by_admin",
            "resolved_at",
            "adjustment_notes",
            "updated_at",
        ]
    )
    return resolution
