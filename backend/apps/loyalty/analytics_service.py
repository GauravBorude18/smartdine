"""Database-driven Admin coupon analytics and reporting aggregations."""

from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.billing.models import Payment
from apps.orders.models import Order

from .models import CustomerDiscountUsage, Discount
from .validators import mask_mobile_number

VALID_PERIODS = ("daily", "weekly", "monthly", "all")


def resolve_period_bounds(period: str | None = None, reference_dt=None):
    """Return normalized period key and local-time window bounds."""
    clean_period = (period or "all").strip().lower()
    if clean_period not in VALID_PERIODS:
        raise ValidationError({"period": "Period must be one of: daily, weekly, monthly, all."})

    now = reference_dt or timezone.localtime()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    if clean_period == "daily":
        return clean_period, today_start, now
    if clean_period == "weekly":
        return clean_period, today_start - timedelta(days=6), now
    if clean_period == "monthly":
        return clean_period, today_start - timedelta(days=29), now
    return clean_period, None, None


def get_completed_paid_usage_queryset(*, start_dt=None, end_dt=None, discount_id: int | None = None):
    """Return CustomerDiscountUsage records backed only by successfully PAID orders."""
    paid_order_payment_exists = Exists(
        Payment.objects.filter(order_id=OuterRef("order_id"), status=Payment.Status.PAID)
    )
    qs = (
        CustomerDiscountUsage.objects.select_related(
            "customer",
            "discount",
            "order",
            "order__table",
            "order__invoice",
        )
        .annotate(
            has_paid_order_payment=paid_order_payment_exists,
            effective_usage_at=Coalesce("order__invoice__paid_at", "updated_at"),
        )
        .exclude(status=CustomerDiscountUsage.Status.RELEASED)
        .exclude(order__status__in=[Order.Status.CANCELLED, Order.Status.REJECTED])
        .filter(
            Q(order__invoice__payment_status="PAID")
            | (Q(order__invoice__isnull=True) & Q(has_paid_order_payment=True))
        )
    )

    if discount_id is not None:
        qs = qs.filter(discount_id=discount_id)
    if start_dt is not None:
        qs = qs.filter(effective_usage_at__gte=start_dt)
    if end_dt is not None:
        qs = qs.filter(effective_usage_at__lte=end_dt)

    return qs.order_by("-effective_usage_at", "-id")


def get_coupon_analytics_report(*, period: str | None = "all", discount_id: int | None = None) -> dict:
    """Aggregate coupon totals, completed paid usage metrics, and masked usage history from MySQL."""
    clean_period, start_dt, end_dt = resolve_period_bounds(period)

    discounts_qs = Discount.objects.all().order_by("id")
    if discount_id is not None:
        discounts_qs = discounts_qs.filter(pk=discount_id)

    discounts_list = list(discounts_qs)
    total_coupons = len(discounts_list)
    active_coupons = sum(1 for d in discounts_list if d.is_active)

    paid_usages = list(
        get_completed_paid_usage_queryset(
            start_dt=start_dt,
            end_dt=end_dt,
            discount_id=discount_id,
        )
    )

    used_discount_ids = {u.discount_id for u in paid_usages}
    used_coupons = len(used_discount_ids)
    unused_coupons = max(0, total_coupons - used_coupons)

    total_discount_amount = sum(
        (u.discount_amount_applied for u in paid_usages),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))
    completed_usage_count = len(paid_usages)

    # Aggregate breakdown per discount across the filtered paid usages
    breakdown_agg = {
        row["discount_id"]: row
        for row in get_completed_paid_usage_queryset(
            start_dt=start_dt,
            end_dt=end_dt,
            discount_id=discount_id,
        )
        .values("discount_id")
        .annotate(
            paid_count=Count("id"),
            total_saved=Coalesce(Sum("discount_amount_applied"), Decimal("0.00")),
        )
    }

    breakdown_by_coupon = []
    for disc in discounts_list:
        agg = breakdown_agg.get(disc.id)
        paid_count = agg["paid_count"] if agg else 0
        saved = Decimal(agg["total_saved"]).quantize(Decimal("0.01")) if agg else Decimal("0.00")
        breakdown_by_coupon.append(
            {
                "id": disc.id,
                "coupon_code": disc.promo_code or disc.name,
                "name": disc.name,
                "promo_code": disc.promo_code,
                "rule_type": disc.rule_type,
                "is_active": disc.is_active,
                "completed_usage_count": paid_count,
                "total_discount_amount": str(saved),
                "is_used": paid_count > 0,
            }
        )

    usage_history = []
    for usage in paid_usages:
        invoice = getattr(usage.order, "invoice", None)
        payment_status = invoice.payment_status if invoice else "PAID"
        usage_dt = usage.effective_usage_at or usage.updated_at or usage.created_at
        usage_history.append(
            {
                "id": usage.id,
                "discount_id": usage.discount_id,
                "coupon_code": usage.discount.promo_code or usage.discount.name,
                "discount_name": usage.discount.name,
                "promo_code": usage.discount.promo_code,
                "rule_type": usage.discount.rule_type,
                "customer_name": usage.customer.full_name,
                "customer_mobile": mask_mobile_number(usage.customer.mobile_number),
                "order_number": usage.order.order_number,
                "table_number": usage.order.table.table_number,
                "discount_amount": str(Decimal(usage.discount_amount_applied).quantize(Decimal("0.01"))),
                "payment_status": payment_status,
                "usage_date": usage_dt.isoformat() if usage_dt else "",
            }
        )

    return {
        "period": clean_period,
        "start_date": start_dt.isoformat() if start_dt else None,
        "end_date": end_dt.isoformat() if end_dt else None,
        "summary": {
            "total_coupons": total_coupons,
            "active_coupons": active_coupons,
            "used_coupons": used_coupons,
            "unused_coupons": unused_coupons,
            "completed_usage_count": completed_usage_count,
            "total_discount_amount": str(total_discount_amount),
        },
        "breakdown_by_coupon": breakdown_by_coupon,
        "usage_history": usage_history,
    }
