"""Atomic loyalty reward points earning, FIFO expiry, redemption, reversal, and Admin analytics."""

from datetime import timedelta
from decimal import Decimal
import secrets

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .analytics_service import resolve_period_bounds
from .models import Customer, RewardConfiguration, RewardTransaction
from .validators import mask_mobile_number


@transaction.atomic
def expire_overdue_points(customer: Customer) -> int:
    """Expire overdue EARNED reward point batches once and write immutable EXPIRED ledger rows."""
    now = timezone.now()
    overdue_lots = list(
        RewardTransaction.objects.select_for_update()
        .filter(
            customer=customer,
            transaction_type=RewardTransaction.TransactionType.EARNED,
            remaining_points__gt=0,
            expires_at__isnull=False,
            expires_at__lte=now,
        )
        .order_by("expires_at", "id")
    )
    if not overdue_lots:
        return 0

    config = RewardConfiguration.get_active()
    expired_total = 0
    for lot in overdue_lots:
        pts = lot.remaining_points
        try:
            with transaction.atomic():
                RewardTransaction.objects.create(
                    customer=customer,
                    order=lot.order,
                    invoice=lot.invoice,
                    transaction_type=RewardTransaction.TransactionType.EXPIRED,
                    points=pts,
                    points_delta=-pts,
                    remaining_points=0,
                    rupee_value=(Decimal(pts) * config.point_value_rupees).quantize(Decimal("0.01")),
                    expires_at=lot.expires_at,
                    idempotency_key=f"EXP_LOT_{lot.id}",
                    notes=f"Expired {pts} pts from reward lot #{lot.id}",
                )
        except IntegrityError:
            pass
        lot.remaining_points = 0
        lot.save(update_fields=["remaining_points"])
        expired_total += pts
    return expired_total


def get_customer_available_points(customer: Customer) -> int:
    """Compute current available (non-expired, unredeemed) integer points balance from ledger."""
    total_delta = (
        RewardTransaction.objects.filter(customer=customer).aggregate(
            total=Coalesce(Sum("points_delta"), 0)
        )["total"]
        or 0
    )
    return max(0, int(total_delta))


def get_customer_reward_summary(customer: Customer, *, limit: int = 20) -> dict:
    """Expire overdue lots and return customer's full reward balance, config, and ledger history."""
    with transaction.atomic():
        Customer.objects.select_for_update().filter(pk=customer.pk).first()
        expire_overdue_points(customer)

        config = RewardConfiguration.get_active()
        earned = (
            RewardTransaction.objects.filter(
                customer=customer,
                transaction_type=RewardTransaction.TransactionType.EARNED,
            ).aggregate(total=Coalesce(Sum("points"), 0))["total"]
            or 0
        )
        raw_redeemed = (
            RewardTransaction.objects.filter(
                customer=customer,
                transaction_type=RewardTransaction.TransactionType.REDEEMED,
            ).aggregate(total=Coalesce(Sum("points"), 0))["total"]
            or 0
        )
        released = (
            RewardTransaction.objects.filter(
                customer=customer,
                transaction_type=RewardTransaction.TransactionType.RELEASED,
            ).aggregate(total=Coalesce(Sum("points"), 0))["total"]
            or 0
        )
        expired = (
            RewardTransaction.objects.filter(
                customer=customer,
                transaction_type=RewardTransaction.TransactionType.EXPIRED,
            ).aggregate(total=Coalesce(Sum("points"), 0))["total"]
            or 0
        )
        available = get_customer_available_points(customer)
        redeemed_net = max(0, int(raw_redeemed) - int(released))

        next_lot = (
            RewardTransaction.objects.filter(
                customer=customer,
                transaction_type=RewardTransaction.TransactionType.EARNED,
                remaining_points__gt=0,
                expires_at__isnull=False,
            )
            .order_by("expires_at")
            .first()
        )

        tx_rows = (
            RewardTransaction.objects.select_related("order", "invoice")
            .filter(customer=customer)
            .order_by("-created_at", "-id")[:limit]
        )

    return {
        "is_enabled": config.is_enabled,
        "available_points": available,
        "available_rupee_value": str(
            (Decimal(available) * config.point_value_rupees).quantize(Decimal("0.01"))
        ),
        "earned_points": int(earned),
        "redeemed_points": redeemed_net,
        "expired_points": int(expired),
        "next_expiry_at": next_lot.expires_at if next_lot else None,
        "config": {
            "is_enabled": config.is_enabled,
            "points_per_100_rupees": str(config.points_per_100_rupees),
            "point_value_rupees": str(config.point_value_rupees),
            "min_redemption_points": config.min_redemption_points,
            "max_redemption_points_per_order": config.max_redemption_points_per_order,
            "reward_expiry_days": config.reward_expiry_days,
            "allow_stacking_with_coupons": config.allow_stacking_with_coupons,
        },
        "transactions": [
            {
                "id": tx.id,
                "transaction_type": tx.transaction_type,
                "points": tx.points,
                "points_delta": tx.points_delta,
                "rupee_value": str(tx.rupee_value),
                "order_number": tx.order.order_number if tx.order else None,
                "invoice_number": tx.invoice.invoice_number if tx.invoice else None,
                "expires_at": tx.expires_at,
                "notes": tx.notes,
                "created_at": tx.created_at,
            }
            for tx in tx_rows
        ],
    }


def evaluate_points_redemption(
    *,
    customer: Customer,
    available_after_coupon: Decimal,
    redeem_points: int,
    has_applied_discount: bool,
) -> tuple[int, Decimal]:
    """Validate reward point redemption rules, anti-stacking, caps, and rupee discount."""
    points = int(redeem_points or 0)
    if points < 0:
        raise ValidationError({"redeem_points": "Redeemed points cannot be negative."})
    if points == 0:
        return 0, Decimal("0.00")

    config = RewardConfiguration.get_active()
    if not config.is_enabled:
        raise ValidationError({"redeem_points": "Reward points redemption is currently disabled."})

    if has_applied_discount and not config.allow_stacking_with_coupons:
        raise ValidationError(
            {
                "redeem_points": (
                    "Stacking reward points with a coupon or automatic discount is not allowed. "
                    "Choose either a discount offer or reward points."
                )
            }
        )

    expire_overdue_points(customer)
    available = get_customer_available_points(customer)

    if points > available:
        raise ValidationError(
            {
                "redeem_points": (
                    f"Insufficient reward points balance (available: {available}, requested: {points})."
                )
            }
        )

    if points < config.min_redemption_points:
        raise ValidationError(
            {
                "redeem_points": (
                    f"Minimum {config.min_redemption_points} points required to redeem."
                )
            }
        )

    if (
        config.max_redemption_points_per_order is not None
        and points > config.max_redemption_points_per_order
    ):
        raise ValidationError(
            {
                "redeem_points": (
                    f"Maximum {config.max_redemption_points_per_order} points allowed per order."
                )
            }
        )

    rupee_discount = (Decimal(points) * config.point_value_rupees).quantize(Decimal("0.01"))
    if available_after_coupon <= Decimal("0.00"):
        raise ValidationError({"redeem_points": "Payable order subtotal is already zero."})

    if rupee_discount > available_after_coupon:
        raise ValidationError(
            {
                "redeem_points": (
                    f"Point discount (₹{rupee_discount}) cannot exceed payable subtotal (₹{available_after_coupon})."
                )
            }
        )

    return points, rupee_discount


@transaction.atomic
def redeem_points_for_order(
    *,
    order,
    customer: Customer,
    redeem_points: int,
    rupee_value: Decimal,
) -> RewardTransaction | None:
    """Lock customer, deduct FIFO from earned lots, and record REDEEMED transaction."""
    if redeem_points <= 0:
        return None

    Customer.objects.select_for_update().get(pk=customer.pk)
    expire_overdue_points(customer)
    available = get_customer_available_points(customer)
    if redeem_points > available:
        raise ValidationError(
            {"redeem_points": f"Insufficient reward points balance ({available} available)."}
        )

    # Deduct FIFO from oldest-expiring earned lots cleanly
    remaining_to_consume = redeem_points
    active_lots = list(
        RewardTransaction.objects.select_for_update()
        .filter(
            customer=customer,
            transaction_type=RewardTransaction.TransactionType.EARNED,
            remaining_points__gt=0,
        )
        .order_by("expires_at", "created_at", "id")
    )
    for lot in active_lots:
        if remaining_to_consume <= 0:
            break
        take = min(lot.remaining_points, remaining_to_consume)
        lot.remaining_points -= take
        lot.save(update_fields=["remaining_points"])
        remaining_to_consume -= take

    tx = RewardTransaction.objects.create(
        customer=customer,
        order=order,
        transaction_type=RewardTransaction.TransactionType.REDEEMED,
        points=redeem_points,
        points_delta=-redeem_points,
        remaining_points=0,
        rupee_value=Decimal(rupee_value).quantize(Decimal("0.01")),
        idempotency_key=f"REDEEM_ORD_{order.id}_{secrets.token_hex(4)}",
        notes=f"Redeemed {redeem_points} pts on {order.order_number}",
    )
    return tx


@transaction.atomic
def release_points_for_order(order, *, reason: str = "Order cancelled/released") -> int:
    """Restore net redeemed points on a cancelled/rejected/adjusted order idempotently."""
    if not order.customer_id:
        return 0

    Customer.objects.select_for_update().get(pk=order.customer_id)
    txs = list(RewardTransaction.objects.select_for_update().filter(order=order))
    redeemed = sum(
        tx.points for tx in txs if tx.transaction_type == RewardTransaction.TransactionType.REDEEMED
    )
    released = sum(
        tx.points for tx in txs if tx.transaction_type == RewardTransaction.TransactionType.RELEASED
    )
    to_release = max(0, redeemed - released)
    if to_release <= 0:
        return 0

    config = RewardConfiguration.get_active()
    release_count = sum(
        1 for tx in txs if tx.transaction_type == RewardTransaction.TransactionType.RELEASED
    )
    RewardTransaction.objects.create(
        customer=order.customer,
        order=order,
        transaction_type=RewardTransaction.TransactionType.RELEASED,
        points=to_release,
        points_delta=to_release,
        remaining_points=0,
        rupee_value=(Decimal(to_release) * config.point_value_rupees).quantize(Decimal("0.01")),
        idempotency_key=f"RELEASE_ORD_{order.id}_{release_count + 1}",
        notes=f"{reason} ({order.order_number})",
    )
    return to_release


@transaction.atomic
def reconcile_order_points_on_subtotal_change(order) -> None:
    """Ensure order points_discount_amount never exceeds post-coupon subtotal after edits."""
    if not order.points_redeemed or order.points_redeemed <= 0:
        return
    avail_after_coupon = max(Decimal("0.00"), order.subtotal - order.discount_amount).quantize(
        Decimal("0.01")
    )
    if order.points_discount_amount > avail_after_coupon:
        release_points_for_order(order, reason="Order subtotal reduced below redeemed point value")
        order.points_redeemed = 0
        order.points_discount_amount = Decimal("0.00")
        order.net_amount = avail_after_coupon
    else:
        order.net_amount = max(
            Decimal("0.00"),
            avail_after_coupon - order.points_discount_amount,
        ).quantize(Decimal("0.01"))


@transaction.atomic
def award_points_for_paid_invoice(invoice) -> RewardTransaction | None:
    """Award loyalty reward points exactly once after verified full payment of an invoice."""
    if (
        not invoice
        or not invoice.customer_id
        or invoice.payment_status != "PAID"
        or invoice.paid_amount <= Decimal("0.00")
    ):
        return None

    config = RewardConfiguration.get_active()
    if not config.is_enabled or config.points_per_100_rupees <= Decimal("0.00"):
        return None

    idempotency_key = f"EARN_INV_{invoice.id}"
    Customer.objects.select_for_update().get(pk=invoice.customer_id)
    existing = RewardTransaction.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing

    # Award points strictly on net spend (taxable_amount after coupon & points discounts)
    eligible_spend = max(Decimal("0.00"), Decimal(invoice.taxable_amount))
    earned_points = int((eligible_spend * config.points_per_100_rupees) // Decimal("100"))
    if earned_points <= 0:
        return None

    expires_at = (
        timezone.now() + timedelta(days=config.reward_expiry_days)
        if config.reward_expiry_days
        else None
    )
    linked_order = invoice.orders.order_by("id").first()
    rupee_val = (Decimal(earned_points) * config.point_value_rupees).quantize(Decimal("0.01"))

    try:
        with transaction.atomic():
            return RewardTransaction.objects.create(
                customer=invoice.customer,
                order=linked_order,
                invoice=invoice,
                transaction_type=RewardTransaction.TransactionType.EARNED,
                points=earned_points,
                points_delta=earned_points,
                remaining_points=earned_points,
                rupee_value=rupee_val,
                expires_at=expires_at,
                idempotency_key=idempotency_key,
                notes=f"Earned {earned_points} pts on paid invoice {invoice.invoice_number}",
            )
    except IntegrityError:
        return RewardTransaction.objects.filter(idempotency_key=idempotency_key).first()


def get_admin_reward_analytics(*, period: str | None = "all") -> dict:
    """Aggregate Admin reward metrics and masked customer reward transaction history."""
    clean_period, start_dt, end_dt = resolve_period_bounds(period)
    config = RewardConfiguration.get_active()

    tx_qs = RewardTransaction.objects.select_related("customer", "order", "invoice").all()
    if start_dt is not None:
        tx_qs = tx_qs.filter(created_at__gte=start_dt)
    if end_dt is not None:
        tx_qs = tx_qs.filter(created_at__lte=end_dt)

    tx_list = list(tx_qs.order_by("-created_at", "-id"))

    earned_pts = sum(
        tx.points for tx in tx_list if tx.transaction_type == RewardTransaction.TransactionType.EARNED
    )
    raw_redeemed_pts = sum(
        tx.points for tx in tx_list if tx.transaction_type == RewardTransaction.TransactionType.REDEEMED
    )
    released_pts = sum(
        tx.points for tx in tx_list if tx.transaction_type == RewardTransaction.TransactionType.RELEASED
    )
    expired_pts = sum(
        tx.points for tx in tx_list if tx.transaction_type == RewardTransaction.TransactionType.EXPIRED
    )
    redeemed_pts = max(0, raw_redeemed_pts - released_pts)

    total_outstanding_pts = max(
        0,
        int(
            RewardTransaction.objects.aggregate(total=Coalesce(Sum("points_delta"), 0))["total"]
            or 0
        ),
    )
    redeemed_rupee_value = (
        Decimal(redeemed_pts) * config.point_value_rupees
    ).quantize(Decimal("0.01"))
    customers_with_rewards = (
        RewardTransaction.objects.values("customer_id").distinct().count()
    )

    return {
        "period": clean_period,
        "start_date": start_dt.isoformat() if start_dt else None,
        "end_date": end_dt.isoformat() if end_dt else None,
        "config": {
            "is_enabled": config.is_enabled,
            "points_per_100_rupees": str(config.points_per_100_rupees),
            "point_value_rupees": str(config.point_value_rupees),
            "min_redemption_points": config.min_redemption_points,
            "max_redemption_points_per_order": config.max_redemption_points_per_order,
            "reward_expiry_days": config.reward_expiry_days,
            "allow_stacking_with_coupons": config.allow_stacking_with_coupons,
        },
        "summary": {
            "total_earned_points": earned_pts,
            "total_redeemed_points": redeemed_pts,
            "total_expired_points": expired_pts,
            "outstanding_points_liability": total_outstanding_pts,
            "total_redeemed_rupee_value": str(redeemed_rupee_value),
            "participating_customers": customers_with_rewards,
        },
        "transactions": [
            {
                "id": tx.id,
                "customer_name": tx.customer.full_name,
                "customer_mobile": mask_mobile_number(tx.customer.mobile_number),
                "transaction_type": tx.transaction_type,
                "points": tx.points,
                "points_delta": tx.points_delta,
                "rupee_value": str(tx.rupee_value),
                "order_number": tx.order.order_number if tx.order else None,
                "invoice_number": tx.invoice.invoice_number if tx.invoice else None,
                "expires_at": tx.expires_at,
                "notes": tx.notes,
                "created_at": tx.created_at,
            }
            for tx in tx_list[:100]
        ],
    }
