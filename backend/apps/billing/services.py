"""Atomic billing, GST calculation, invoice generation, payment reconciliation, and Razorpay services."""

import hashlib
import hmac
import json
import secrets
from decimal import Decimal

import requests
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.orders.models import Order, OrderItem
from apps.tables.models import GuestSession, RestaurantTable

from .models import (
    Invoice,
    Payment,
    PaymentAuditLog,
    RestaurantSetting,
    WebhookEventLog,
)


def _generate_invoice_number() -> str:
    stamp = timezone.localtime().strftime("%Y%m%d")
    suffix = secrets.token_hex(3).upper()
    return f"INV-{stamp}-{suffix}"


def is_razorpay_configured() -> bool:
    """Return True only when live/test Razorpay credentials are configured in settings."""
    key_id = getattr(settings, "RAZORPAY_KEY_ID", "").strip()
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "").strip()
    return bool(key_id and key_secret)


def calculate_orders_gst_summary(orders: list[Order], setting: RestaurantSetting) -> dict:
    """Compute server-side Decimal subtotal, discount, taxable, CGST/SGST, and item snapshots."""
    if not orders:
        raise ValidationError({"orders": "At least one order is required to generate an invoice."})

    default_gst = (setting.default_cgst_rate + setting.default_sgst_rate).quantize(Decimal("0.01"))
    all_lines = []
    included_orders = []
    excluded_statuses = {
        OrderItem.Status.CANCELLED,
        OrderItem.Status.REPLACED,
        OrderItem.Status.UNAVAILABLE,
    }

    for order in orders:
        order_had_item = False
        for oi in order.items.select_related("menu_item").all():
            if oi.item_status in excluded_statuses:
                continue
            if order.status == Order.Status.SERVED and oi.item_status != OrderItem.Status.SERVED:
                continue

            is_taxable = oi.menu_item.is_taxable if oi.menu_item else True
            if not setting.gst_enabled or not is_taxable:
                eff_gst = Decimal("0.00")
            elif oi.menu_item and oi.menu_item.gst_rate is not None:
                eff_gst = Decimal(oi.menu_item.gst_rate).quantize(Decimal("0.01"))
            else:
                eff_gst = default_gst

            order_had_item = True
            all_lines.append(
                {
                    "order_number": order.order_number,
                    "name": oi.item_name_snapshot,
                    "quantity": oi.quantity,
                    "unit_price": str(oi.unit_price_snapshot),
                    "line_total": oi.line_total,
                    "is_taxable": is_taxable,
                    "gst_rate": eff_gst,
                }
            )
        if order_had_item:
            included_orders.append(order)

    if not all_lines:
        raise ValidationError({"orders": "Selected orders do not contain any billable served items."})

    total_subtotal = sum((line["line_total"] for line in all_lines), Decimal("0.00")).quantize(
        Decimal("0.01")
    )
    total_coupon_discount = min(
        total_subtotal,
        sum((o.discount_amount for o in included_orders), Decimal("0.00")).quantize(Decimal("0.01")),
    )
    total_points_redeemed = sum(
        (int(getattr(o, "points_redeemed", 0) or 0) for o in included_orders)
    )
    total_points_discount = min(
        max(Decimal("0.00"), total_subtotal - total_coupon_discount),
        sum(
            (Decimal(getattr(o, "points_discount_amount", Decimal("0.00")) or Decimal("0.00")) for o in included_orders),
            Decimal("0.00"),
        ).quantize(Decimal("0.01")),
    )
    total_discount = (total_coupon_discount + total_points_discount).quantize(Decimal("0.01"))
    taxable_total = max(Decimal("0.00"), total_subtotal - total_discount).quantize(Decimal("0.01"))

    # Proportionally allocate discount across order line totals so taxable sum stays exact.
    remaining_discount = min(total_discount, total_subtotal)
    total_cgst = Decimal("0.00")
    total_sgst = Decimal("0.00")
    snapshots = []

    for idx, line in enumerate(all_lines):
        line_gross = line["line_total"]
        if idx == len(all_lines) - 1:
            line_disc = remaining_discount
        elif total_subtotal > Decimal("0.00") and total_discount > Decimal("0.00"):
            line_disc = (line_gross * total_discount / total_subtotal).quantize(Decimal("0.01"))
            line_disc = min(line_disc, remaining_discount)
        else:
            line_disc = Decimal("0.00")

        remaining_discount = (remaining_discount - line_disc).quantize(Decimal("0.01"))
        line_taxable = max(Decimal("0.00"), line_gross - line_disc).quantize(Decimal("0.01"))

        eff_gst = line["gst_rate"]
        cgst_r = (eff_gst / Decimal("2")).quantize(Decimal("0.01"))
        sgst_r = (eff_gst - cgst_r).quantize(Decimal("0.01"))
        line_cgst = (line_taxable * cgst_r / Decimal("100")).quantize(Decimal("0.01"))
        line_sgst = (line_taxable * sgst_r / Decimal("100")).quantize(Decimal("0.01"))

        total_cgst += line_cgst
        total_sgst += line_sgst

        snapshots.append(
            {
                "order_number": line["order_number"],
                "name": line["name"],
                "quantity": line["quantity"],
                "unit_price": line["unit_price"],
                "line_total": str(line_gross),
                "discount_allocated": str(line_disc),
                "taxable_amount": str(line_taxable),
                "is_taxable": line["is_taxable"],
                "gst_rate": str(eff_gst),
                "cgst_rate": str(cgst_r),
                "cgst_amount": str(line_cgst),
                "sgst_rate": str(sgst_r),
                "sgst_amount": str(line_sgst),
            }
        )

    grand_total = (taxable_total + total_cgst + total_sgst).quantize(Decimal("0.01"))
    avg_cgst_rate = setting.default_cgst_rate if setting.gst_enabled else Decimal("0.00")
    avg_sgst_rate = setting.default_sgst_rate if setting.gst_enabled else Decimal("0.00")

    return {
        "order_numbers": [o.order_number for o in orders],
        "items_snapshot": snapshots,
        "subtotal": total_subtotal,
        "discount_amount": total_coupon_discount,
        "points_redeemed": total_points_redeemed,
        "points_discount_amount": total_points_discount,
        "taxable_amount": taxable_total,
        "cgst_rate": avg_cgst_rate,
        "cgst_amount": total_cgst.quantize(Decimal("0.01")),
        "sgst_rate": avg_sgst_rate,
        "sgst_amount": total_sgst.quantize(Decimal("0.01")),
        "grand_total": grand_total,
    }


def _reconcile_invoice_balances_locked(invoice: Invoice, actor=None, action_note: str = "") -> Invoice:
    """Recompute paid_amount, outstanding_amount, payment_status, and bill_status under row lock."""
    old_status = invoice.payment_status

    # Include both direct invoice payments and linked ORDER_TIME prepayments without double counting.
    verified_paid = (
        Payment.objects.filter(
            Q(invoice=invoice) | Q(order__invoice=invoice),
            status=Payment.Status.PAID,
        )
        .distinct()
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    ).quantize(Decimal("0.01"))

    refunded_total = (
        Payment.objects.filter(
            Q(invoice=invoice) | Q(order__invoice=invoice),
            status=Payment.Status.REFUNDED,
        )
        .distinct()
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    ).quantize(Decimal("0.01"))

    # Link any previously unlinked ORDER_TIME payments on invoice orders cleanly.
    Payment.objects.filter(order__invoice=invoice, invoice__isnull=True).update(invoice=invoice)

    net_paid = max(Decimal("0.00"), verified_paid - refunded_total).quantize(Decimal("0.01"))
    outstanding = max(Decimal("0.00"), invoice.grand_total - net_paid).quantize(Decimal("0.01"))

    if refunded_total > Decimal("0.00") and net_paid == Decimal("0.00") and verified_paid == Decimal("0.00"):
        next_status = Invoice.PaymentStatus.REFUNDED
        next_bill_status = Invoice.BillStatus.OPEN
    elif outstanding == Decimal("0.00") and invoice.grand_total > Decimal("0.00"):
        next_status = Invoice.PaymentStatus.PAID
        next_bill_status = Invoice.BillStatus.COMPLETED
        if not invoice.paid_at:
            invoice.paid_at = timezone.now()
    elif net_paid > Decimal("0.00"):
        next_status = Invoice.PaymentStatus.PARTIALLY_PAID
        next_bill_status = Invoice.BillStatus.OPEN
    else:
        has_failed = Payment.objects.filter(
            Q(invoice=invoice) | Q(order__invoice=invoice),
            status=Payment.Status.FAILED,
        ).exists()
        next_status = Invoice.PaymentStatus.FAILED if has_failed and old_status == Invoice.PaymentStatus.FAILED else Invoice.PaymentStatus.PENDING
        next_bill_status = Invoice.BillStatus.OPEN

    invoice.paid_amount = net_paid
    invoice.outstanding_amount = outstanding
    invoice.payment_status = next_status
    invoice.bill_status = next_bill_status
    invoice.save(
        update_fields=[
            "paid_amount",
            "outstanding_amount",
            "payment_status",
            "bill_status",
            "paid_at",
            "updated_at",
        ]
    )

    if old_status != next_status:
        PaymentAuditLog.objects.create(
            invoice=invoice,
            action="STATUS_CHANGED",
            old_status=old_status,
            new_status=next_status,
            amount=net_paid,
            actor=actor,
            notes=action_note or f"Invoice balance reconciled (paid={net_paid}, due={outstanding})",
        )
        from apps.realtime.broadcast import broadcast_table_event

        broadcast_table_event(
            invoice.table,
            f"PAYMENT_{next_status}",
            f"Bill {invoice.invoice_number} (Table {invoice.table.table_number}) payment status: {next_status}.",
            invoice_id=invoice.id,
            payment_status=next_status,
        )

    if (
        next_status == Invoice.PaymentStatus.PAID
        and next_bill_status == Invoice.BillStatus.COMPLETED
    ):
        _release_table_and_session_after_full_payment(invoice, actor=actor)
        from apps.loyalty.rewards_service import award_points_for_paid_invoice

        award_points_for_paid_invoice(invoice)

    return invoice


def _release_table_and_session_after_full_payment(invoice: Invoice, *, actor=None) -> None:
    """Deactivate completed guest session and release table to AVAILABLE after full payment."""
    has_unserved_session_orders = bool(
        invoice.guest_session_token
        and Order.objects.filter(
            table_id=invoice.table_id,
            guest_session_token=invoice.guest_session_token,
            status__in=[
                Order.Status.PENDING,
                Order.Status.ACCEPTED,
                Order.Status.PREPARING,
                Order.Status.READY,
            ],
        ).exists()
    )

    if invoice.guest_session_token and not has_unserved_session_orders:
        GuestSession.objects.filter(
            table_id=invoice.table_id,
            session_token=invoice.guest_session_token,
            is_active=True,
        ).update(is_active=False)

    table = RestaurantTable.objects.select_for_update().get(pk=invoice.table_id)
    if not table.is_active or table.status == RestaurantTable.Status.INACTIVE:
        return

    has_other_open_bills = (
        Invoice.objects.filter(
            table_id=table.id,
            bill_status=Invoice.BillStatus.OPEN,
            outstanding_amount__gt=Decimal("0.00"),
        )
        .exclude(pk=invoice.pk)
        .exists()
    )
    active_tokens = list(
        GuestSession.objects.filter(
            table_id=table.id,
            is_active=True,
            expires_at__gt=timezone.now(),
        ).values_list("session_token", flat=True)
    )
    has_other_active_orders = bool(
        active_tokens
        and Order.objects.filter(
            table_id=table.id,
            guest_session_token__in=active_tokens,
            status__in=[
                Order.Status.PENDING,
                Order.Status.ACCEPTED,
                Order.Status.PREPARING,
                Order.Status.READY,
            ],
        ).exists()
    )

    if not has_other_open_bills and not has_other_active_orders and table.status != RestaurantTable.Status.AVAILABLE:
        from apps.realtime.broadcast import broadcast_table_event

        old_table_status = table.status
        if table.assigned_waiter_id:
            # When a Waiter manages the table, require cleaning -> CLEANING COMPLETED before AVAILABLE.
            table.status = RestaurantTable.Status.WAITING_CLEANING
            table.cleaning_status = RestaurantTable.CleaningStatus.WAITING
            table.save(update_fields=["status", "cleaning_status", "updated_at"])
            PaymentAuditLog.objects.create(
                invoice=invoice,
                action="TABLE_WAITING_CLEANING",
                old_status=old_table_status,
                new_status=RestaurantTable.Status.WAITING_CLEANING,
                amount=invoice.paid_amount,
                actor=actor,
                notes=f"Table {table.table_number} settled ({invoice.invoice_number}); awaiting waiter cleaning",
            )
            broadcast_table_event(
                table,
                "TABLE_WAITING_CLEANING",
                f"Table {table.table_number} bill settled and is waiting for cleaning.",
            )
        else:
            table.status = RestaurantTable.Status.AVAILABLE
            table.cleaning_status = RestaurantTable.CleaningStatus.NONE
            table.save(update_fields=["status", "cleaning_status", "updated_at"])
            PaymentAuditLog.objects.create(
                invoice=invoice,
                action="TABLE_RELEASED",
                old_status=old_table_status,
                new_status=RestaurantTable.Status.AVAILABLE,
                amount=invoice.paid_amount,
                actor=actor,
                notes=f"Table {table.table_number} released after full settlement of {invoice.invoice_number}",
            )
            broadcast_table_event(
                table,
                "TABLE_AVAILABLE",
                f"Table {table.table_number} is now AVAILABLE.",
            )


def _populate_invoice_from_orders(
    *,
    invoice: Invoice,
    orders: list[Order],
    setting: RestaurantSetting,
) -> Invoice:
    calc = calculate_orders_gst_summary(orders, setting)
    invoice.invoice_type = (
        Invoice.InvoiceType.CONSOLIDATED_TABLE
        if len(orders) > 1
        else Invoice.InvoiceType.SINGLE_ORDER
    )
    invoice.order_numbers_snapshot = calc["order_numbers"]
    invoice.items_snapshot = calc["items_snapshot"]
    invoice.subtotal = calc["subtotal"]
    invoice.discount_amount = calc["discount_amount"]
    invoice.points_redeemed = calc["points_redeemed"]
    invoice.points_discount_amount = calc["points_discount_amount"]
    invoice.taxable_amount = calc["taxable_amount"]
    invoice.cgst_rate = calc["cgst_rate"]
    invoice.cgst_amount = calc["cgst_amount"]
    invoice.sgst_rate = calc["sgst_rate"]
    invoice.sgst_amount = calc["sgst_amount"]
    invoice.grand_total = calc["grand_total"]

    if not invoice.served_at:
        served_candidates = [o.updated_at for o in orders if o.status == Order.Status.SERVED]
        invoice.served_at = min(served_candidates) if served_candidates else timezone.now()

    invoice.save()
    return _reconcile_invoice_balances_locked(invoice)


@transaction.atomic
def ensure_invoice_for_served_order(order: Order) -> Invoice:
    """Create or consolidate an OPEN table-visit invoice when Kitchen marks an order SERVED."""
    order = Order.objects.select_for_update().select_related("table", "customer", "invoice").get(pk=order.pk)
    setting = RestaurantSetting.get_active()

    if order.invoice_id:
        invoice = Invoice.objects.select_for_update().get(pk=order.invoice_id)
        if invoice.payment_status == Invoice.PaymentStatus.PAID:
            return invoice
        linked_orders = list(
            Order.objects.select_related("customer")
            .prefetch_related("items__menu_item")
            .filter(invoice=invoice, status=Order.Status.SERVED)
            .order_by("created_at")
        )
        return _populate_invoice_from_orders(invoice=invoice, orders=linked_orders, setting=setting)

    # Check if an active uncompleted invoice already exists for the same table visit / guest session.
    open_invoice = (
        Invoice.objects.select_for_update()
        .filter(
            table=order.table,
            guest_session_token=order.guest_session_token,
            bill_status=Invoice.BillStatus.OPEN,
        )
        .exclude(payment_status=Invoice.PaymentStatus.PAID)
        .order_by("-created_at")
        .first()
    )

    if open_invoice:
        order.invoice = open_invoice
        order.save(update_fields=["invoice", "updated_at"])
        if order.customer and not open_invoice.customer_id:
            open_invoice.customer = order.customer
            open_invoice.customer_name_snapshot = order.customer.full_name
            open_invoice.customer_mobile_snapshot = order.customer.mobile_number
        linked_orders = list(
            Order.objects.select_related("customer")
            .prefetch_related("items__menu_item")
            .filter(invoice=open_invoice, status=Order.Status.SERVED)
            .order_by("created_at")
        )
        return _populate_invoice_from_orders(invoice=open_invoice, orders=linked_orders, setting=setting)

    customer_name = (
        order.customer.full_name if order.customer else order.customer_name
    )
    customer_mobile = order.customer.mobile_number if order.customer else ""

    invoice = Invoice.objects.create(
        invoice_number=_generate_invoice_number(),
        table=order.table,
        customer=order.customer,
        guest_session_token=order.guest_session_token,
        restaurant_name_snapshot=setting.restaurant_name,
        restaurant_address_snapshot=setting.address,
        restaurant_phone_snapshot=setting.phone,
        restaurant_gstin_snapshot=setting.gstin,
        table_number_snapshot=order.table.table_number,
        customer_name_snapshot=customer_name,
        customer_mobile_snapshot=customer_mobile,
        served_at=timezone.now(),
    )
    order.invoice = invoice
    order.save(update_fields=["invoice", "updated_at"])

    PaymentAuditLog.objects.create(
        invoice=invoice,
        action="INVOICE_CREATED",
        old_status="",
        new_status=Invoice.PaymentStatus.PENDING,
        notes=f"Auto-created on SERVED order {order.order_number}",
    )

    loaded_order = (
        Order.objects.select_related("customer")
        .prefetch_related("items__menu_item")
        .get(pk=order.pk)
    )
    return _populate_invoice_from_orders(invoice=invoice, orders=[loaded_order], setting=setting)


@transaction.atomic
def create_or_consolidate_invoice(
    *,
    table_id: int | None = None,
    order_ids: list[int] | None = None,
    generated_by=None,
) -> Invoice:
    """Create a single-order or consolidated table-visit invoice, preventing duplicates."""
    setting = RestaurantSetting.get_active()

    if order_ids:
        orders = list(
            Order.objects.select_for_update()
            .select_related("table", "customer", "invoice")
            .prefetch_related("items__menu_item")
            .filter(id__in=order_ids, status=Order.Status.SERVED)
            .order_by("created_at")
        )
    elif table_id is not None:
        orders = list(
            Order.objects.select_for_update()
            .select_related("table", "customer", "invoice")
            .prefetch_related("items__menu_item")
            .filter(table_id=table_id, invoice__isnull=True, status=Order.Status.SERVED)
            .order_by("created_at")
        )
    else:
        raise ValidationError({"detail": "Provide table_id or order_ids."})

    if not orders:
        # Check if an open invoice already exists for this table / orders to avoid duplicates.
        if order_ids:
            existing_inv_ids = set(
                Order.objects.filter(
                    id__in=order_ids,
                    status=Order.Status.SERVED,
                    invoice__isnull=False,
                ).values_list("invoice_id", flat=True)
            )
            if len(existing_inv_ids) == 1:
                return Invoice.objects.get(pk=next(iter(existing_inv_ids)))
            if Order.objects.filter(id__in=order_ids).exclude(
                status__in=[Order.Status.SERVED, Order.Status.CANCELLED, Order.Status.REJECTED]
            ).exists():
                raise ValidationError({"orders": "Only SERVED orders can be included in an invoice."})
        elif table_id is not None:
            existing_open = (
                Invoice.objects.filter(
                    table_id=table_id,
                    bill_status=Invoice.BillStatus.OPEN,
                )
                .exclude(payment_status=Invoice.PaymentStatus.PAID)
                .order_by("-created_at")
                .first()
            )
            if existing_open:
                return existing_open
        raise ValidationError({"orders": "No eligible served orders found."})

    table_set = {o.table_id for o in orders}
    if len(table_set) > 1:
        raise ValidationError({"orders": "Consolidated invoice orders must belong to the same table."})

    already_paid = [o for o in orders if o.invoice and o.invoice.payment_status == Invoice.PaymentStatus.PAID]
    if already_paid:
        raise ValidationError({"orders": "One or more selected orders are already on a PAID invoice."})

    # If all selected orders already belong to the exact same open invoice, return it idempotently.
    existing_open_invoices = {o.invoice_id for o in orders if o.invoice_id is not None}
    if len(existing_open_invoices) == 1 and all(o.invoice_id is not None for o in orders):
        return Invoice.objects.get(pk=next(iter(existing_open_invoices)))

    if len(existing_open_invoices) > 1:
        raise ValidationError(
            {"orders": "Orders already belong to different open invoices."}
        )

    target_table = orders[0].table
    target_customer = next((o.customer for o in orders if o.customer_id), None)
    guest_token = orders[0].guest_session_token

    if not existing_open_invoices and guest_token:
        session_open_inv = (
            Invoice.objects.select_for_update()
            .filter(
                table=target_table,
                guest_session_token=guest_token,
                bill_status=Invoice.BillStatus.OPEN,
            )
            .exclude(payment_status=Invoice.PaymentStatus.PAID)
            .order_by("-created_at")
            .first()
        )
        if session_open_inv:
            existing_open_invoices.add(session_open_inv.id)

    if len(existing_open_invoices) == 1:
        invoice = Invoice.objects.select_for_update().get(pk=next(iter(existing_open_invoices)))
        for o in orders:
            if o.invoice_id != invoice.id:
                o.invoice = invoice
                o.save(update_fields=["invoice", "updated_at"])
        all_orders = list(
            Order.objects.select_related("customer")
            .prefetch_related("items__menu_item")
            .filter(invoice=invoice, status=Order.Status.SERVED)
            .order_by("created_at")
        )
        return _populate_invoice_from_orders(invoice=invoice, orders=all_orders, setting=setting)

    customer_name = target_customer.full_name if target_customer else orders[0].customer_name
    customer_mobile = target_customer.mobile_number if target_customer else ""

    invoice = Invoice.objects.create(
        invoice_number=_generate_invoice_number(),
        table=target_table,
        customer=target_customer,
        guest_session_token=guest_token,
        restaurant_name_snapshot=setting.restaurant_name,
        restaurant_address_snapshot=setting.address,
        restaurant_phone_snapshot=setting.phone,
        restaurant_gstin_snapshot=setting.gstin,
        table_number_snapshot=target_table.table_number,
        customer_name_snapshot=customer_name,
        customer_mobile_snapshot=customer_mobile,
        generated_by=generated_by,
        served_at=timezone.now(),
    )

    Order.objects.filter(id__in=[o.id for o in orders]).update(invoice=invoice)
    PaymentAuditLog.objects.create(
        invoice=invoice,
        action="INVOICE_CREATED",
        old_status="",
        new_status=Invoice.PaymentStatus.PENDING,
        actor=generated_by,
        notes=f"Invoice created for orders {', '.join(o.order_number for o in orders)}",
    )
    return _populate_invoice_from_orders(invoice=invoice, orders=orders, setting=setting)


@transaction.atomic
def record_admin_payment(
    *,
    invoice_id: int,
    amount: Decimal,
    payment_method: str,
    admin_user,
    transaction_reference: str = "",
    remarks: str = "",
) -> Invoice:
    """Authorized Admin action to record partial or full Cash/UPI/Card payment with audit trail."""
    invoice = Invoice.objects.select_for_update().filter(pk=invoice_id).first()
    if not invoice:
        raise NotFound("Invoice not found.")
    if invoice.payment_status == Invoice.PaymentStatus.PAID:
        raise ValidationError({"detail": "This invoice is already fully paid."})

    clean_amount = Decimal(amount).quantize(Decimal("0.01"))
    if clean_amount <= Decimal("0.00"):
        raise ValidationError({"amount": "Payment amount must be greater than zero."})
    if clean_amount > invoice.outstanding_amount:
        raise ValidationError(
            {"amount": f"Payment cannot exceed outstanding balance of ₹{invoice.outstanding_amount}."}
        )

    payment = Payment.objects.create(
        invoice=invoice,
        customer=invoice.customer,
        payment_mode=Payment.Mode.AFTER_MEAL,
        payment_method=payment_method,
        status=Payment.Status.PAID,
        amount=clean_amount,
        transaction_reference=(transaction_reference or "").strip(),
        remarks=(remarks or "").strip(),
        recorded_by=admin_user,
        paid_at=timezone.now(),
    )
    PaymentAuditLog.objects.create(
        invoice=invoice,
        payment=payment,
        action="CASH_RECORDED" if payment_method == Payment.Method.CASH else "MANUAL_ADJUSTMENT",
        old_status=invoice.payment_status,
        new_status=invoice.payment_status,
        amount=clean_amount,
        actor=admin_user,
        notes=f"{payment_method} payment of ₹{clean_amount}. {remarks}".strip(),
    )
    return _reconcile_invoice_balances_locked(invoice, actor=admin_user)


@transaction.atomic
def record_admin_refund(
    *,
    invoice_id: int,
    amount: Decimal,
    admin_user,
    remarks: str = "",
) -> Invoice:
    """Record a verified refund on an invoice and adjust balances/audit trail."""
    invoice = Invoice.objects.select_for_update().filter(pk=invoice_id).first()
    if not invoice:
        raise NotFound("Invoice not found.")

    clean_amount = Decimal(amount).quantize(Decimal("0.01"))
    if clean_amount <= Decimal("0.00") or clean_amount > invoice.paid_amount:
        raise ValidationError(
            {"amount": f"Refund must be between ₹0.01 and paid amount ₹{invoice.paid_amount}."}
        )

    payment = Payment.objects.create(
        invoice=invoice,
        customer=invoice.customer,
        payment_mode=Payment.Mode.AFTER_MEAL,
        payment_method=Payment.Method.CASH,
        status=Payment.Status.REFUNDED,
        amount=clean_amount,
        remarks=(remarks or "Admin refund").strip(),
        recorded_by=admin_user,
        paid_at=timezone.now(),
    )
    PaymentAuditLog.objects.create(
        invoice=invoice,
        payment=payment,
        action="REFUND_RECORDED",
        old_status=invoice.payment_status,
        new_status=invoice.payment_status,
        amount=clean_amount,
        actor=admin_user,
        notes=remarks or "Refund processed",
    )

    from apps.orders.models import OrderItemResolution

    OrderItemResolution.objects.filter(
        order__invoice=invoice,
        adjustment_status=OrderItemResolution.AdjustmentStatus.REFUND_PENDING,
    ).update(
        adjustment_status=OrderItemResolution.AdjustmentStatus.SETTLED,
        resolved_by_admin=admin_user,
        resolved_at=timezone.now(),
        adjustment_notes=(remarks or "Settled via Admin invoice refund").strip()[:255],
    )

    return _reconcile_invoice_balances_locked(invoice, actor=admin_user, action_note="Refund recorded")


@transaction.atomic
def create_razorpay_gateway_order(
    *,
    customer,
    guest_session_token: str,
    invoice_id: int | None = None,
    order_id: int | None = None,
    amount: Decimal | None = None,
) -> dict:
    """Create a server-side Razorpay order for either an Invoice or ORDER_TIME Order."""
    invoice = None
    order = None
    setting = RestaurantSetting.get_active()

    if invoice_id is not None:
        invoice = Invoice.objects.select_for_update().select_related("table").filter(pk=invoice_id).first()
        if not invoice:
            raise NotFound("Invoice not found.")
        if invoice.guest_session_token != guest_session_token and (
            not customer or invoice.customer_id != customer.id
        ):
            raise PermissionDenied("You are not authorized to pay for this invoice.")
        if invoice.outstanding_amount <= Decimal("0.00"):
            raise ValidationError({"detail": "This invoice has no outstanding balance."})
        payable = Decimal(amount).quantize(Decimal("0.01")) if amount else invoice.outstanding_amount
        if payable <= Decimal("0.00") or payable > invoice.outstanding_amount:
            raise ValidationError({"amount": "Invalid payment amount."})
        receipt = invoice.invoice_number
    elif order_id is not None:
        order = (
            Order.objects.select_for_update()
            .select_related("table", "customer")
            .prefetch_related("items__menu_item")
            .filter(pk=order_id)
            .first()
        )
        if not order:
            raise NotFound("Order not found.")
        if order.guest_session_token != guest_session_token:
            raise PermissionDenied("You are not authorized to pay for this order.")
        calc = calculate_orders_gst_summary([order], setting)
        already_paid = (
            Payment.objects.filter(order=order, status=Payment.Status.PAID).aggregate(
                total=Sum("amount")
            )["total"]
            or Decimal("0.00")
        )
        due = max(Decimal("0.00"), calc["grand_total"] - already_paid).quantize(Decimal("0.01"))
        if due <= Decimal("0.00"):
            raise ValidationError({"detail": "This order is already fully prepaid."})
        payable = due
        receipt = order.order_number
    else:
        raise ValidationError({"detail": "Either invoice_id or order_id is required."})

    if not is_razorpay_configured():
        return {
            "gateway_configured": False,
            "mode": "TEST_PLACEHOLDER",
            "detail": (
                "Razorpay credentials are not configured. Online payments are disabled in this environment; "
                "use Counter Cash/UPI/Card recorded by Admin."
            ),
            "invoice_id": invoice.id if invoice else None,
            "order_id": order.id if order else None,
            "payable_amount": str(payable),
            "currency": "INR",
        }

    key_id = settings.RAZORPAY_KEY_ID.strip()
    key_secret = settings.RAZORPAY_KEY_SECRET.strip()
    amount_paise = int((payable * Decimal("100")).quantize(Decimal("1")))

    resp = requests.post(
        "https://api.razorpay.com/v1/orders",
        auth=(key_id, key_secret),
        json={
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "notes": {
                "invoice_id": str(invoice.id) if invoice else "",
                "order_id": str(order.id) if order else "",
            },
        },
        timeout=12,
    )
    if resp.status_code >= 400:
        raise ValidationError({"detail": f"Gateway order creation failed ({resp.status_code})."})

    rzp_order = resp.json()
    payment = Payment.objects.create(
        invoice=invoice,
        order=order,
        customer=customer,
        payment_mode=Payment.Mode.ORDER_TIME if order else Payment.Mode.AFTER_MEAL,
        payment_method=Payment.Method.RAZORPAY,
        status=Payment.Status.PENDING,
        amount=payable,
        gateway_order_id=rzp_order["id"],
    )
    return {
        "gateway_configured": True,
        "mode": "RAZORPAY",
        "key_id": key_id,
        "gateway_order_id": rzp_order["id"],
        "payment_id": payment.id,
        "amount": amount_paise,
        "payable_amount": str(payable),
        "currency": "INR",
    }


def _verify_hmac_sha256(message: str, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (signature or "").strip())


@transaction.atomic
def verify_razorpay_payment_signature(
    *,
    gateway_order_id: str,
    gateway_payment_id: str,
    gateway_signature: str,
    guest_session_token: str | None = None,
) -> Payment:
    """Verify Razorpay HMAC-SHA256 signature and mark Payment PAID idempotently."""
    key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "").strip()
    if not key_secret:
        raise ValidationError(
            {"detail": "Razorpay credentials are not configured; payment verification rejected."}
        )

    payment = (
        Payment.objects.select_for_update()
        .select_related("invoice", "order")
        .filter(gateway_order_id=gateway_order_id)
        .first()
    )
    if not payment:
        raise NotFound("Pending payment order not found.")

    if guest_session_token:
        owner_token = (
            payment.invoice.guest_session_token
            if payment.invoice
            else (payment.order.guest_session_token if payment.order else "")
        )
        if owner_token != guest_session_token:
            raise PermissionDenied("You are not authorized to verify this payment.")

    expected_msg = f"{gateway_order_id}|{gateway_payment_id}"
    is_valid_sig = _verify_hmac_sha256(expected_msg, gateway_signature, key_secret)

    if payment.status == Payment.Status.PAID:
        if not is_valid_sig:
            raise ValidationError({"signature": "Invalid payment signature."})
        if payment.gateway_payment_id == gateway_payment_id:
            if payment.invoice_id:
                locked_inv = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
                payment.invoice = _reconcile_invoice_balances_locked(locked_inv)
            return payment
        raise ValidationError({"detail": "This gateway order is already settled."})

    if not is_valid_sig:
        payment.status = Payment.Status.FAILED
        payment.gateway_payment_id = None
        payment.remarks = "Invalid gateway signature"
        payment.save(update_fields=["status", "remarks", "updated_at"])
        if payment.invoice:
            PaymentAuditLog.objects.create(
                invoice=payment.invoice,
                payment=payment,
                action="PAYMENT_FAILED",
                old_status=payment.invoice.payment_status,
                new_status=payment.invoice.payment_status,
                amount=payment.amount,
                notes="Invalid Razorpay payment signature rejected.",
            )
            _reconcile_invoice_balances_locked(payment.invoice)
        raise ValidationError({"signature": "Invalid payment signature."})

    # Idempotency check if same gateway_payment_id was already recorded.
    dup = Payment.objects.filter(gateway_payment_id=gateway_payment_id).exclude(pk=payment.pk).first()
    if dup:
        raise ValidationError({"detail": "Duplicate gateway payment ID detected."})

    payment.status = Payment.Status.PAID
    payment.gateway_payment_id = gateway_payment_id
    payment.gateway_signature = gateway_signature
    payment.transaction_reference = gateway_payment_id
    payment.paid_at = timezone.now()
    payment.save(
        update_fields=[
            "status",
            "gateway_payment_id",
            "gateway_signature",
            "transaction_reference",
            "paid_at",
            "updated_at",
        ]
    )

    if payment.invoice:
        locked_inv = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
        PaymentAuditLog.objects.create(
            invoice=locked_inv,
            payment=payment,
            action="GATEWAY_VERIFIED",
            old_status=locked_inv.payment_status,
            new_status=locked_inv.payment_status,
            amount=payment.amount,
            notes=f"Razorpay payment verified: {gateway_payment_id}",
        )
        payment.invoice = _reconcile_invoice_balances_locked(locked_inv)

    return payment


@transaction.atomic
def process_razorpay_webhook(*, raw_body: bytes, signature: str, event_id: str) -> dict:
    """Verify Razorpay webhook signature, deduplicate by event_id, and reconcile payment."""
    webhook_secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "").strip()
    if not webhook_secret:
        raise ValidationError({"detail": "Razorpay webhook secret is not configured."})

    if not _verify_hmac_sha256(raw_body.decode("utf-8"), signature, webhook_secret):
        raise PermissionDenied("Invalid webhook signature.")

    payload = json.loads(raw_body.decode("utf-8"))
    resolved_event_id = (event_id or payload.get("id") or "").strip()
    if not resolved_event_id:
        raise ValidationError({"detail": "Webhook event ID is required for idempotency."})

    try:
        with transaction.atomic():
            WebhookEventLog.objects.create(
                provider="razorpay",
                event_id=resolved_event_id,
                event_type=payload.get("event", "unknown"),
                payload=payload,
            )
    except IntegrityError:
        return {"status": "duplicate_ignored", "event_id": resolved_event_id}

    event_name = payload.get("event", "")
    entity = (
        payload.get("payload", {}).get("payment", {}).get("entity", {})
    )
    gw_order_id = entity.get("order_id")
    gw_payment_id = entity.get("id")

    if event_name == "payment.captured" and gw_order_id and gw_payment_id:
        payment = Payment.objects.select_for_update().filter(gateway_order_id=gw_order_id).first()
        if payment and payment.status != Payment.Status.PAID:
            payment.status = Payment.Status.PAID
            payment.gateway_payment_id = gw_payment_id
            payment.transaction_reference = gw_payment_id
            payment.paid_at = timezone.now()
            payment.save(
                update_fields=[
                    "status",
                    "gateway_payment_id",
                    "transaction_reference",
                    "paid_at",
                    "updated_at",
                ]
            )
            if payment.invoice_id:
                locked_inv = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
                PaymentAuditLog.objects.create(
                    invoice=locked_inv,
                    payment=payment,
                    action="WEBHOOK_PROCESSED",
                    old_status=locked_inv.payment_status,
                    new_status=locked_inv.payment_status,
                    amount=payment.amount,
                    notes=f"Webhook payment.captured processed ({gw_payment_id})",
                )
                _reconcile_invoice_balances_locked(locked_inv)
    elif event_name == "payment.failed" and gw_order_id:
        payment = Payment.objects.select_for_update().filter(gateway_order_id=gw_order_id).first()
        if payment and payment.status == Payment.Status.PENDING:
            payment.status = Payment.Status.FAILED
            payment.remarks = entity.get("error_description") or "Gateway payment failed"
            payment.save(update_fields=["status", "remarks", "updated_at"])
            if payment.invoice_id:
                locked_inv = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
                PaymentAuditLog.objects.create(
                    invoice=locked_inv,
                    payment=payment,
                    action="PAYMENT_FAILED",
                    old_status=locked_inv.payment_status,
                    new_status=locked_inv.payment_status,
                    amount=payment.amount,
                    notes=f"Webhook payment.failed ({resolved_event_id})",
                )
                _reconcile_invoice_balances_locked(locked_inv)

    return {"status": "processed", "event_id": resolved_event_id}
