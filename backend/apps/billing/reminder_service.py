"""Unpaid invoice alert detection and 30m -> 1h -> hourly reminder scheduler."""

from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Invoice, PaymentReminder


def calculate_due_reminder_stage(served_at, now=None) -> int:
    """
    Determine reminder stage from elapsed time since SERVED:
      - Stage 1: >= 30 mins and < 60 mins
      - Stage 2: >= 60 mins (1 hour) and < 120 mins
      - Stage N (N >= 3): >= (N - 1) * 60 mins (hourly thereafter)
    """
    if not served_at:
        return 0
    now = now or timezone.now()
    elapsed_mins = (now - served_at).total_seconds() / 60.0
    if elapsed_mins < 30:
        return 0
    if elapsed_mins < 60:
        return 1
    return int(elapsed_mins // 60) + 1


@transaction.atomic
def evaluate_and_create_due_reminders(now=None) -> list[PaymentReminder]:
    """Create missing reminder records for unpaid SERVED invoices; stops automatically once PAID."""
    now = now or timezone.now()
    unpaid_invoices = (
        Invoice.objects.select_for_update()
        .filter(
            outstanding_amount__gt=Decimal("0.00"),
            payment_status__in=[
                Invoice.PaymentStatus.PENDING,
                Invoice.PaymentStatus.PARTIALLY_PAID,
                Invoice.PaymentStatus.FAILED,
            ],
            served_at__isnull=False,
        )
        .prefetch_related("reminders")
    )

    created = []
    for inv in unpaid_invoices:
        due_stage = calculate_due_reminder_stage(inv.served_at, now=now)
        if due_stage <= 0:
            continue

        existing_stages = {r.reminder_stage for r in inv.reminders.all()}
        if due_stage in existing_stages:
            continue

        elapsed_mins = int((now - inv.served_at).total_seconds() // 60)
        label = (
            "30+ min alert"
            if due_stage == 1
            else "1 hour alert"
            if due_stage == 2
            else f"{due_stage - 1}h hourly alert"
        )
        msg = (
            f"[{label}] Table {inv.table_number_snapshot} • {inv.invoice_number} "
            f"has unpaid balance ₹{inv.outstanding_amount} ({elapsed_mins}m since served)."
        )
        try:
            with transaction.atomic():
                reminder = PaymentReminder.objects.create(
                    invoice=inv,
                    reminder_stage=due_stage,
                    message=msg,
                )
                created.append(reminder)
        except IntegrityError:
            continue

    return created


def get_active_unpaid_alerts(now=None) -> list[dict]:
    """Return active unpaid payment pending alerts for Admin Dashboard oversight."""
    now = now or timezone.now()
    evaluate_and_create_due_reminders(now=now)

    unpaid = (
        Invoice.objects.filter(
            outstanding_amount__gt=Decimal("0.00"),
            payment_status__in=[
                Invoice.PaymentStatus.PENDING,
                Invoice.PaymentStatus.PARTIALLY_PAID,
                Invoice.PaymentStatus.FAILED,
            ],
        )
        .prefetch_related("reminders")
        .order_by("served_at", "created_at")
    )

    alerts = []
    for inv in unpaid:
        ref_time = inv.served_at or inv.created_at
        elapsed_mins = max(0, int((now - ref_time).total_seconds() // 60))
        latest_reminder = inv.reminders.order_by("-reminder_stage").first()
        alerts.append(
            {
                "invoice_id": inv.id,
                "invoice_number": inv.invoice_number,
                "table_number": inv.table_number_snapshot,
                "customer_name": inv.customer_name_snapshot,
                "customer_mobile": inv.customer_mobile_snapshot,
                "grand_total": str(inv.grand_total),
                "paid_amount": str(inv.paid_amount),
                "outstanding_amount": str(inv.outstanding_amount),
                "payment_status": inv.payment_status,
                "elapsed_minutes": elapsed_mins,
                "reminder_stage": latest_reminder.reminder_stage if latest_reminder else 0,
                "reminder_message": latest_reminder.message if latest_reminder else None,
            }
        )
    return alerts
