"""Transactional Waiter business logic: serving, table support, payment check, complaints & cleaning."""

import secrets

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.billing.models import Invoice, Payment
from apps.orders.models import Order
from apps.orders.services import transition_kitchen_order_status
from apps.realtime.broadcast import (
    broadcast_complaint_event,
    broadcast_order_event,
    broadcast_table_event,
)
from apps.tables.models import GuestSession, RestaurantTable

from .models import (
    Complaint,
    CustomerServiceRequest,
    PaymentInquiry,
    StaffAuditLog,
    TableCleaningLog,
)
from .serializers import (
    ComplaintSerializer,
    CustomerServiceRequestSerializer,
    PaymentInquirySerializer,
    TableCleaningLogSerializer,
)


def _generate_complaint_number() -> str:
    stamp = timezone.localtime().strftime("%Y%m%d")
    return f"CMP-{stamp}-{secrets.token_hex(3).upper()}"


def _assert_waiter_assigned(table: RestaurantTable, user: User) -> None:
    """Enforce strict Waiter table assignment isolation unless user is ADMIN."""
    if user.role == User.Role.ADMIN:
        return
    if user.role != User.Role.WAITER or table.assigned_waiter_id != user.id:
        raise PermissionDenied("You are only authorized to manage tables assigned to you.")


def _log_audit(*, actor: User, action: str, table: RestaurantTable | None = None, order: Order | None = None, details: str = "") -> StaffAuditLog:
    return StaffAuditLog.objects.create(
        actor=actor,
        actor_role=actor.role,
        action=action,
        table=table,
        order=order,
        details=details,
    )


def get_table_cleaning_blockers(table: RestaurantTable) -> list[str]:
    """Check whether any active orders, unpaid invoices, or unresolved complaints block table cleaning/release."""
    blockers = []

    incomplete_orders = Order.objects.filter(
        table=table,
        status__in=[
            Order.Status.PENDING,
            Order.Status.ACCEPTED,
            Order.Status.PREPARING,
            Order.Status.READY,
        ],
    ).values_list("order_number", "status")
    for ord_num, st in incomplete_orders:
        blockers.append(f"Order {ord_num} is still {st}.")

    # Any SERVED order in the current active guest session (or unbilled) whose invoice is not PAID
    unbilled_served = Order.objects.filter(
        table=table,
        status=Order.Status.SERVED,
        invoice__isnull=True,
    ).values_list("order_number", flat=True)
    for ord_num in unbilled_served:
        blockers.append(f"Served order {ord_num} has no settled bill yet.")

    unpaid_invoices = Invoice.objects.filter(
        table=table,
    ).exclude(payment_status=Invoice.PaymentStatus.PAID)
    for inv in unpaid_invoices:
        blockers.append(
            f"Bill {inv.invoice_number} is {inv.payment_status} (Due: ₹{inv.outstanding_amount})."
        )

    unresolved_complaints = Complaint.objects.filter(
        table=table,
        status__in=[
            Complaint.Status.OPEN,
            Complaint.Status.IN_PROGRESS,
            Complaint.Status.ESCALATED,
        ],
    ).values_list("complaint_number", "status")
    for cmp_num, st in unresolved_complaints:
        blockers.append(f"Complaint {cmp_num} is still {st}.")

    return blockers


def get_waiter_dashboard_snapshot(waiter_user: User) -> dict:
    """Return Waiter's assigned tables, order queues, payment status checks, complaints, and cleaning cards."""
    tables = list(
        RestaurantTable.objects.select_related("assigned_waiter", "last_cleaned_by")
        .filter(assigned_waiter=waiter_user, is_active=True)
        .order_by("table_number")
    )
    table_ids = [t.id for t in tables]

    orders = list(
        Order.objects.select_related(
            "table",
            "table__assigned_waiter",
            "applied_discount",
            "accepted_by",
            "served_by",
            "invoice",
        )
        .prefetch_related("items", "order_time_payments")
        .filter(table_id__in=table_ids)
        .exclude(status__in=[Order.Status.CANCELLED, Order.Status.REJECTED])
        .order_by("-created_at")
    )

    invoices = list(
        Invoice.objects.select_related("table")
        .prefetch_related("payments")
        .filter(table_id__in=table_ids)
        .order_by("-created_at")
    )

    service_requests = list(
        CustomerServiceRequest.objects.select_related("table", "order", "handled_by")
        .filter(table_id__in=table_ids)
        .order_by("-created_at")[:60]
    )

    complaints = list(
        Complaint.objects.select_related("table", "order", "raised_by", "assigned_admin", "resolved_by")
        .filter(table_id__in=table_ids)
        .order_by("-created_at")[:60]
    )

    payment_inquiries = list(
        PaymentInquiry.objects.select_related("table", "invoice", "order", "waiter", "admin_reviewed_by")
        .filter(table_id__in=table_ids)
        .order_by("-created_at")[:50]
    )

    cleaning_logs = list(
        TableCleaningLog.objects.select_related("table", "waiter")
        .filter(table_id__in=table_ids)
        .order_by("-started_at")[:40]
    )

    # Active guest sessions per table
    active_sessions_by_table = {}
    for gs in GuestSession.objects.filter(
        table_id__in=table_ids, is_active=True, expires_at__gt=timezone.now()
    ):
        active_sessions_by_table.setdefault(gs.table_id, set()).add(gs.session_token)

    table_cards = []
    payment_pending_count = 0
    payment_partial_count = 0
    payment_completed_count = 0

    for table in tables:
        active_tokens = active_sessions_by_table.get(table.id, set())
        t_orders = [o for o in orders if o.table_id == table.id]
        # Prefer orders from current guest session; fall back to latest uncompleted or most recent order
        current_orders = [
            o for o in t_orders if o.guest_session_token in active_tokens
        ] or [
            o for o in t_orders if not o.invoice or o.invoice.bill_status != Invoice.BillStatus.COMPLETED
        ]
        if not current_orders and table.status in (
            RestaurantTable.Status.WAITING_CLEANING,
            RestaurantTable.Status.CLEANING,
            RestaurantTable.Status.OCCUPIED,
        ):
            current_orders = t_orders[:1]

        latest_order = current_orders[0] if current_orders else None
        t_invoices = [i for i in invoices if i.table_id == table.id]
        open_inv = next(
            (i for i in t_invoices if i.bill_status == Invoice.BillStatus.OPEN),
            None,
        )
        if not open_inv and t_invoices and table.status != RestaurantTable.Status.AVAILABLE:
            open_inv = t_invoices[0]

        # Aggregate payment info
        if open_inv:
            gw_tx = open_inv.payments.order_by("-created_at").first()
            payment_info = {
                "invoice_id": open_inv.id,
                "bill_number": open_inv.invoice_number,
                "order_numbers": open_inv.order_numbers_snapshot,
                "total_bill": str(open_inv.grand_total),
                "discount": str(open_inv.discount_amount),
                "points_discount": str(open_inv.points_discount_amount),
                "gst": str((open_inv.cgst_amount + open_inv.sgst_amount)),
                "paid_amount": str(open_inv.paid_amount),
                "remaining_amount": str(open_inv.outstanding_amount),
                "payment_status": open_inv.payment_status,
                "bill_status": open_inv.bill_status,
                "gateway_status": (
                    f"{gw_tx.payment_method}:{gw_tx.status}"
                    + (f" ({gw_tx.gateway_payment_id})" if gw_tx.gateway_payment_id else "")
                )
                if gw_tx
                else "NONE",
            }
            if open_inv.payment_status in (Invoice.PaymentStatus.PENDING, Invoice.PaymentStatus.FAILED):
                payment_pending_count += 1
            elif open_inv.payment_status == Invoice.PaymentStatus.PARTIALLY_PAID:
                payment_partial_count += 1
            elif open_inv.payment_status == Invoice.PaymentStatus.PAID:
                payment_completed_count += 1
        else:
            prepaid = sum(
                (
                    p.amount
                    for o in current_orders
                    for p in o.order_time_payments.all()
                    if p.status == Payment.Status.PAID
                ),
                0,
            )
            payment_info = {
                "invoice_id": None,
                "bill_number": None,
                "order_numbers": [o.order_number for o in current_orders],
                "total_bill": str(sum((o.net_amount for o in current_orders), 0)),
                "discount": str(sum((o.discount_amount for o in current_orders), 0)),
                "points_discount": str(sum((o.points_discount_amount for o in current_orders), 0)),
                "gst": "0.00",
                "paid_amount": str(prepaid),
                "remaining_amount": str(max(0, sum((o.net_amount for o in current_orders), 0) - prepaid)),
                "payment_status": "PENDING" if current_orders else "NONE",
                "bill_status": "OPEN" if current_orders else "NONE",
                "gateway_status": "NONE",
            }

        open_reqs = [r for r in service_requests if r.table_id == table.id and r.status != CustomerServiceRequest.Status.RESOLVED]
        open_cmps = [c for c in complaints if c.table_id == table.id and c.status != Complaint.Status.RESOLVED]
        blockers = get_table_cleaning_blockers(table)

        table_cards.append(
            {
                "id": table.id,
                "table_number": table.table_number,
                "capacity": table.capacity,
                "status": table.status,
                "cleaning_status": table.cleaning_status,
                "last_cleaned_at": table.last_cleaned_at,
                "customer_name": latest_order.customer_name if latest_order else None,
                "latest_order": {
                    "id": latest_order.id,
                    "order_number": latest_order.order_number,
                    "status": latest_order.status,
                    "created_at": latest_order.created_at,
                    "served_at": latest_order.served_at,
                }
                if latest_order
                else None,
                "active_orders": [
                    {
                        "id": o.id,
                        "order_number": o.order_number,
                        "status": o.status,
                        "customer_name": o.customer_name,
                        "net_amount": str(o.net_amount),
                        "created_at": o.created_at,
                        "served_at": o.served_at,
                        "items": [
                            {
                                "id": oi.id,
                                "item_name": oi.item_name_snapshot,
                                "quantity": oi.quantity,
                                "item_status": oi.item_status,
                            }
                            for oi in o.items.all()
                        ],
                    }
                    for o in current_orders
                ],
                "payment_info": payment_info,
                "open_requests_count": len(open_reqs),
                "open_complaints_count": len(open_cmps),
                "escalated_complaints_count": sum(1 for c in open_cmps if c.status == Complaint.Status.ESCALATED),
                "cleaning_blockers": blockers,
                "ready_for_cleaning": len(blockers) == 0 and table.status != RestaurantTable.Status.AVAILABLE,
            }
        )

    serialized_orders = []
    for o in orders[:50]:
        serialized_orders.append(
            {
                "id": o.id,
                "order_number": o.order_number,
                "table_id": o.table_id,
                "table_number": o.table.table_number,
                "customer_name": o.customer_name or "Guest",
                "status": o.status,
                "subtotal": str(o.subtotal),
                "discount_amount": str(o.discount_amount),
                "net_amount": str(o.net_amount),
                "created_at": o.created_at,
                "served_by_name": o.served_by.full_name if o.served_by else None,
                "served_at": o.served_at,
                "items": [
                    {
                        "id": oi.id,
                        "item_name_snapshot": oi.item_name_snapshot,
                        "quantity": oi.quantity,
                        "item_status": oi.item_status,
                        "special_instructions": oi.special_instructions,
                    }
                    for oi in o.items.all()
                ],
            }
        )

    return {
        "waiter": {
            "id": waiter_user.id,
            "full_name": waiter_user.full_name,
            "username": waiter_user.username,
        },
        "summary": {
            "assigned_tables": len(tables),
            "new_orders": sum(1 for o in orders if o.status == Order.Status.PENDING),
            "preparing_orders": sum(
                1 for o in orders if o.status in (Order.Status.ACCEPTED, Order.Status.PREPARING)
            ),
            "ready_to_serve": sum(1 for o in orders if o.status == Order.Status.READY),
            "served_orders": sum(1 for o in orders if o.status == Order.Status.SERVED),
            "payment_pending": payment_pending_count,
            "payment_partially_paid": payment_partial_count,
            "payment_completed": payment_completed_count,
            "open_requests": sum(
                1 for r in service_requests if r.status != CustomerServiceRequest.Status.RESOLVED
            ),
            "open_complaints": sum(1 for c in complaints if c.status != Complaint.Status.RESOLVED),
            "admin_escalations": sum(
                1 for c in complaints if c.status == Complaint.Status.ESCALATED
            ),
            "waiting_for_cleaning": sum(
                1
                for t in tables
                if t.status == RestaurantTable.Status.WAITING_CLEANING
                or t.cleaning_status == RestaurantTable.CleaningStatus.WAITING
            ),
            "cleaning_in_progress": sum(
                1
                for t in tables
                if t.status == RestaurantTable.Status.CLEANING
                or t.cleaning_status == RestaurantTable.CleaningStatus.CLEANING
            ),
            "cleaning_completed": sum(
                1 for c in cleaning_logs if c.status == TableCleaningLog.Status.COMPLETED
            ),
        },
        "tables": table_cards,
        "orders": serialized_orders,
        "service_requests": CustomerServiceRequestSerializer(service_requests, many=True).data,
        "complaints": ComplaintSerializer(complaints, many=True).data,
        "payment_inquiries": PaymentInquirySerializer(payment_inquiries, many=True).data,
        "cleaning_logs": TableCleaningLogSerializer(cleaning_logs, many=True).data,
    }


@transaction.atomic
def mark_order_served_by_waiter(*, order_id: int, waiter_user: User) -> Order:
    """Allow an assigned Waiter to mark a READY order as SERVED with audit trail."""
    order = (
        Order.objects.select_for_update()
        .select_related("table")
        .filter(pk=order_id)
        .first()
    )
    if not order:
        raise NotFound("Order not found.")
    _assert_waiter_assigned(order.table, waiter_user)
    if order.status != Order.Status.READY:
        raise ValidationError(
            {"detail": f"Only READY orders can be marked SERVED by Waiter (current status: {order.status})."}
        )

    served_order = transition_kitchen_order_status(
        order_id=order_id,
        target_status=Order.Status.SERVED,
        staff_user=waiter_user,
    )
    _log_audit(
        actor=waiter_user,
        action="ORDER_SERVED",
        table=served_order.table,
        order=served_order,
        details=f"Waiter @{waiter_user.username} served {served_order.order_number} at Table {served_order.table.table_number}",
    )
    return served_order


@transaction.atomic
def create_service_request(
    *,
    table: RestaurantTable,
    request_type: str,
    message: str = "",
    order_id: int | None = None,
    guest_session_token: str = "",
    customer_name: str = "Guest",
    actor: User | None = None,
) -> CustomerServiceRequest:
    """Create a table customer service/support request and alert assigned Waiter & Admin."""
    if actor is not None:
        _assert_waiter_assigned(table, actor)

    linked_order = None
    if order_id is not None:
        linked_order = Order.objects.filter(pk=order_id, table=table).first()
        if not linked_order:
            raise ValidationError({"order_id": "Order does not belong to this table."})

    req = CustomerServiceRequest.objects.create(
        table=table,
        order=linked_order,
        guest_session_token=guest_session_token,
        customer_name=(customer_name or "Guest").strip()[:100],
        request_type=request_type,
        message=(message or "").strip(),
        handled_by=actor if actor and actor.role == User.Role.WAITER else None,
        status=CustomerServiceRequest.Status.OPEN,
    )
    if actor:
        _log_audit(
            actor=actor,
            action="SERVICE_REQUEST_CREATED",
            table=table,
            order=linked_order,
            details=f"{req.get_request_type_display()} logged for Table {table.table_number}",
        )
    broadcast_table_event(
        table,
        "SERVICE_REQUEST_CREATED",
        f"{req.get_request_type_display()} requested at Table {table.table_number}.",
        request_id=req.id,
        request_type=req.request_type,
    )
    return req


@transaction.atomic
def update_service_request(
    *,
    request_id: int,
    status_value: str,
    resolution_notes: str = "",
    staff_user: User,
) -> CustomerServiceRequest:
    """Resolve or progress a CustomerServiceRequest by assigned Waiter or Admin."""
    req = (
        CustomerServiceRequest.objects.select_for_update()
        .select_related("table", "order")
        .filter(pk=request_id)
        .first()
    )
    if not req:
        raise NotFound("Service request not found.")
    _assert_waiter_assigned(req.table, staff_user)

    req.status = status_value
    req.resolution_notes = (resolution_notes or "").strip()
    req.handled_by = staff_user
    if status_value == CustomerServiceRequest.Status.RESOLVED and not req.resolved_at:
        req.resolved_at = timezone.now()
    req.save()

    _log_audit(
        actor=staff_user,
        action="SERVICE_REQUEST_UPDATED",
        table=req.table,
        order=req.order,
        details=f"Service request #{req.id} ({req.request_type}) marked {status_value}",
    )
    broadcast_table_event(
        req.table,
        "SERVICE_REQUEST_UPDATED",
        f"Support request on Table {req.table.table_number} is now {status_value}.",
        request_id=req.id,
        status=req.status,
    )
    return req


@transaction.atomic
def record_payment_inquiry(
    *,
    table_id: int,
    invoice_id: int | None = None,
    order_id: int | None = None,
    customer_response: str,
    notes: str = "",
    notify_admin: bool = False,
    waiter_user: User,
) -> PaymentInquiry:
    """Record Waiter table payment check and notify Admin without ever marking invoice PAID."""
    table = RestaurantTable.objects.filter(pk=table_id, is_active=True).first()
    if not table:
        raise NotFound("Table not found.")
    _assert_waiter_assigned(table, waiter_user)

    invoice = None
    if invoice_id is not None:
        invoice = Invoice.objects.filter(pk=invoice_id, table=table).first()
        if not invoice:
            raise ValidationError({"invoice_id": "Invoice does not belong to this table."})
    else:
        invoice = Invoice.objects.filter(table=table).order_by("-created_at").first()

    order = None
    if order_id is not None:
        order = Order.objects.filter(pk=order_id, table=table).first()
        if not order:
            raise ValidationError({"order_id": "Order does not belong to this table."})
    elif invoice:
        order = invoice.orders.order_by("-created_at").first()

    gw_snapshot = "NO_INVOICE"
    if invoice:
        latest_tx = invoice.payments.order_by("-created_at").first()
        if latest_tx:
            gw_snapshot = f"{latest_tx.payment_method}:{latest_tx.status}"
            if latest_tx.gateway_payment_id:
                gw_snapshot += f" ({latest_tx.gateway_payment_id})"
        else:
            gw_snapshot = f"INVOICE:{invoice.payment_status}"

    should_notify = bool(
        notify_admin
        or customer_response
        in (PaymentInquiry.CustomerResponse.CASH_READY, PaymentInquiry.CustomerResponse.ISSUE)
    )

    inquiry = PaymentInquiry.objects.create(
        table=table,
        invoice=invoice,
        order=order,
        waiter=waiter_user,
        customer_response=customer_response,
        gateway_status_snapshot=gw_snapshot,
        notes=(notes or "").strip(),
        notified_admin=should_notify,
    )
    _log_audit(
        actor=waiter_user,
        action="PAYMENT_INQUIRY",
        table=table,
        order=order,
        details=f"Waiter recorded payment check ({customer_response}) on Table {table.table_number}: {gw_snapshot}",
    )
    if should_notify:
        broadcast_table_event(
            table,
            "PAYMENT_INQUIRY_ALERT",
            f"Waiter @{waiter_user.username} requested Admin payment verification for Table {table.table_number} ({customer_response}).",
            inquiry_id=inquiry.id,
        )
    return inquiry


@transaction.atomic
def create_complaint(
    *,
    table_id: int,
    order_id: int | None = None,
    category: str,
    priority: str,
    title: str,
    description: str,
    waiter_notes: str = "",
    escalate_to_admin: bool = False,
    waiter_user: User,
) -> Complaint:
    """Create a complaint on an assigned table and optionally escalate immediately to Admin."""
    table = RestaurantTable.objects.filter(pk=table_id, is_active=True).first()
    if not table:
        raise NotFound("Table not found.")
    _assert_waiter_assigned(table, waiter_user)

    linked_order = None
    if order_id is not None:
        linked_order = Order.objects.filter(pk=order_id, table=table).first()
        if not linked_order:
            raise ValidationError({"order_id": "Order does not belong to this table."})

    now = timezone.now()
    status_val = Complaint.Status.ESCALATED if escalate_to_admin else Complaint.Status.OPEN
    complaint = Complaint.objects.create(
        complaint_number=_generate_complaint_number(),
        table=table,
        order=linked_order,
        raised_by=waiter_user,
        category=category,
        priority=priority,
        status=status_val,
        title=title.strip(),
        description=description.strip(),
        waiter_notes=(waiter_notes or "").strip(),
        escalated_at=now if escalate_to_admin else None,
    )
    _log_audit(
        actor=waiter_user,
        action="COMPLAINT_ESCALATED" if escalate_to_admin else "COMPLAINT_CREATED",
        table=table,
        order=linked_order,
        details=f"Complaint {complaint.complaint_number} ({priority} {category}) created on Table {table.table_number}",
    )
    broadcast_complaint_event(
        complaint,
        "COMPLAINT_ESCALATED" if escalate_to_admin else "COMPLAINT_CREATED",
        f"Complaint {complaint.complaint_number} on Table {table.table_number} ({priority}).",
    )
    return complaint


@transaction.atomic
def update_complaint_by_waiter(
    *,
    complaint_id: int,
    waiter_user: User,
    status_value: str | None = None,
    waiter_notes: str | None = None,
) -> Complaint:
    """Allow Waiter to add notes, resolve minor non-escalated complaints, or escalate major ones to Admin."""
    complaint = (
        Complaint.objects.select_for_update()
        .select_related("table", "order")
        .filter(pk=complaint_id)
        .first()
    )
    if not complaint:
        raise NotFound("Complaint not found.")
    _assert_waiter_assigned(complaint.table, waiter_user)

    if complaint.status == Complaint.Status.RESOLVED:
        raise ValidationError({"detail": "Complaint is already resolved."})

    if waiter_notes is not None:
        complaint.waiter_notes = waiter_notes.strip()

    if status_value:
        if status_value == Complaint.Status.RESOLVED and (
            complaint.status == Complaint.Status.ESCALATED
            or complaint.category in (Complaint.Category.REFUND_REQUEST, Complaint.Category.PAYMENT_ISSUE)
            or complaint.priority in (Complaint.Priority.HIGH, Complaint.Priority.CRITICAL)
        ):
            raise ValidationError(
                {
                    "detail": (
                        "Major, escalated, payment, or refund complaints require Admin approval to resolve."
                    )
                }
            )
        complaint.status = status_value
        if status_value == Complaint.Status.ESCALATED and not complaint.escalated_at:
            complaint.escalated_at = timezone.now()
        elif status_value == Complaint.Status.RESOLVED:
            complaint.resolution_action = Complaint.ResolutionAction.RESOLVED_MINOR
            complaint.resolved_by = waiter_user
            complaint.resolved_at = timezone.now()

    complaint.save()
    _log_audit(
        actor=waiter_user,
        action=f"COMPLAINT_{complaint.status}",
        table=complaint.table,
        order=complaint.order,
        details=f"Waiter updated {complaint.complaint_number} -> {complaint.status}",
    )
    broadcast_complaint_event(
        complaint,
        f"COMPLAINT_{complaint.status}",
        f"Complaint {complaint.complaint_number} updated to {complaint.status}.",
    )
    return complaint


@transaction.atomic
def update_complaint_by_admin(
    *,
    complaint_id: int,
    admin_user: User,
    priority: str | None = None,
    status_value: str | None = None,
    admin_instructions: str | None = None,
    resolution_action: str | None = None,
) -> Complaint:
    """Admin review of complaints: set priority, send instructions, approve actions, and mark RESOLVED."""
    complaint = (
        Complaint.objects.select_for_update()
        .select_related("table", "order")
        .filter(pk=complaint_id)
        .first()
    )
    if not complaint:
        raise NotFound("Complaint not found.")

    complaint.assigned_admin = admin_user
    if priority:
        complaint.priority = priority
    if admin_instructions is not None:
        complaint.admin_instructions = admin_instructions.strip()
    if resolution_action:
        complaint.resolution_action = resolution_action
    if status_value:
        complaint.status = status_value
        if status_value == Complaint.Status.RESOLVED:
            complaint.resolved_by = admin_user
            complaint.resolved_at = timezone.now()

    complaint.save()
    _log_audit(
        actor=admin_user,
        action="ADMIN_COMPLAINT_UPDATED",
        table=complaint.table,
        order=complaint.order,
        details=f"Admin updated {complaint.complaint_number}: {complaint.status} ({complaint.resolution_action})",
    )
    broadcast_complaint_event(
        complaint,
        "ADMIN_COMPLAINT_UPDATED",
        f"Admin responded to {complaint.complaint_number} (Table {complaint.table.table_number}).",
    )
    return complaint


@transaction.atomic
def start_table_cleaning(*, table_id: int, waiter_user: User, notes: str = "") -> tuple[RestaurantTable, TableCleaningLog]:
    """Verify no active orders/unpaid bills/unresolved complaints remain, then transition table to CLEANING."""
    table = RestaurantTable.objects.select_for_update().filter(pk=table_id, is_active=True).first()
    if not table:
        raise NotFound("Table not found.")
    _assert_waiter_assigned(table, waiter_user)

    blockers = get_table_cleaning_blockers(table)
    if blockers:
        raise ValidationError(
            {
                "detail": "Cannot start table cleaning until all orders, payments, and complaints are settled.",
                "blockers": blockers,
            }
        )

    GuestSession.objects.filter(table=table, is_active=True).update(is_active=False)
    table.status = RestaurantTable.Status.CLEANING
    table.cleaning_status = RestaurantTable.CleaningStatus.CLEANING
    table.save(update_fields=["status", "cleaning_status", "updated_at"])

    log = TableCleaningLog.objects.create(
        table=table,
        waiter=waiter_user,
        status=TableCleaningLog.Status.CLEANING,
        notes=(notes or "").strip(),
    )
    _log_audit(
        actor=waiter_user,
        action="CLEANING_STARTED",
        table=table,
        details=f"Waiter @{waiter_user.username} started cleaning Table {table.table_number}",
    )
    broadcast_table_event(
        table,
        "TABLE_CLEANING_STARTED",
        f"Table {table.table_number} is now CLEANING.",
    )
    return table, log


@transaction.atomic
def complete_table_cleaning(*, table_id: int, waiter_user: User, notes: str = "") -> tuple[RestaurantTable, TableCleaningLog]:
    """Confirm cleaning completion, verify all readiness gates, mark AVAILABLE, and allow new guests."""
    table = RestaurantTable.objects.select_for_update().filter(pk=table_id, is_active=True).first()
    if not table:
        raise NotFound("Table not found.")
    _assert_waiter_assigned(table, waiter_user)

    blockers = get_table_cleaning_blockers(table)
    if blockers:
        raise ValidationError(
            {
                "detail": "Table readiness verification failed. Resolve all pending items before making table AVAILABLE.",
                "blockers": blockers,
            }
        )

    now = timezone.now()
    GuestSession.objects.filter(table=table, is_active=True).update(is_active=False)

    log = (
        TableCleaningLog.objects.select_for_update()
        .filter(table=table, status=TableCleaningLog.Status.CLEANING)
        .order_by("-started_at")
        .first()
    )
    if log:
        log.status = TableCleaningLog.Status.COMPLETED
        log.completed_at = now
        if notes:
            log.notes = notes.strip()
        log.save(update_fields=["status", "completed_at", "notes"])
    else:
        log = TableCleaningLog.objects.create(
            table=table,
            waiter=waiter_user,
            status=TableCleaningLog.Status.COMPLETED,
            notes=(notes or "").strip(),
            completed_at=now,
        )

    table.status = RestaurantTable.Status.AVAILABLE
    table.cleaning_status = RestaurantTable.CleaningStatus.COMPLETED
    table.last_cleaned_by = waiter_user
    table.last_cleaned_at = now
    table.save(update_fields=["status", "cleaning_status", "last_cleaned_by", "last_cleaned_at", "updated_at"])

    _log_audit(
        actor=waiter_user,
        action="CLEANING_COMPLETED",
        table=table,
        details=f"Table {table.table_number} cleaning completed by @{waiter_user.username}; table marked AVAILABLE",
    )
    broadcast_table_event(
        table,
        "TABLE_AVAILABLE",
        f"Table {table.table_number} cleaning completed and is now AVAILABLE.",
    )
    return table, log
