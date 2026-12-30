"""Server-side loyalty evaluation, single-best discount selection, and atomic usage ledger."""

from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Customer, CustomerDiscountUsage, Discount


def get_completed_orders_count(customer: Customer) -> int:
    """Count eligible completed SERVED orders (and PAID invoices once billing is implemented)."""
    from apps.orders.models import Order

    queryset = Order.objects.filter(customer=customer, status=Order.Status.SERVED)
    if hasattr(Order, "invoice"):
        queryset = queryset.filter(
            invoice__isnull=False,
            invoice__payment_status="PAID",
        )
    return queryset.count()


def compute_discount_amount(discount: Discount, subtotal: Decimal) -> Decimal:
    """Calculate exact INR discount using Decimal precision only."""
    if subtotal <= Decimal("0.00") or subtotal < discount.min_order_amount:
        return Decimal("0.00")

    if discount.discount_type == Discount.DiscountType.PERCENTAGE:
        raw = (subtotal * discount.discount_value / Decimal("100")).quantize(Decimal("0.01"))
    else:
        raw = Decimal(discount.discount_value).quantize(Decimal("0.01"))

    if discount.max_discount_amount is not None:
        raw = min(raw, Decimal(discount.max_discount_amount).quantize(Decimal("0.01")))

    return min(raw, subtotal).quantize(Decimal("0.01"))


def _active_usage_queryset(discount: Discount, exclude_order_id: int | None = None):
    qs = CustomerDiscountUsage.objects.filter(
        discount=discount,
        status__in=[
            CustomerDiscountUsage.Status.APPLIED,
            CustomerDiscountUsage.Status.REDEEMED,
        ],
    )
    if exclude_order_id is not None:
        qs = qs.exclude(order_id=exclude_order_id)
    return qs


def check_discount_eligibility(
    *,
    discount: Discount,
    customer: Customer,
    subtotal: Decimal,
    completed_count: int,
    now=None,
    exclude_order_id: int | None = None,
    check_min_subtotal: bool = True,
) -> tuple[bool, str, Decimal]:
    """Validate whether a discount can be applied for the customer and order subtotal."""
    now = now or timezone.now()

    if not discount.is_active:
        return False, "This discount is currently inactive.", Decimal("0.00")

    if now < discount.valid_from:
        return False, "This discount offer has not started yet.", Decimal("0.00")

    if now > discount.valid_until:
        return False, "This discount has expired.", Decimal("0.00")

    if discount.rule_type == Discount.RuleType.FIRST_ORDER and completed_count != 0:
        return (
            False,
            "First-order discount is valid only before your first completed order.",
            Decimal("0.00"),
        )

    if discount.rule_type == Discount.RuleType.SECOND_ORDER and completed_count != 1:
        return (
            False,
            "Second-order discount is valid only on your second order.",
            Decimal("0.00"),
        )

    if discount.rule_type == Discount.RuleType.REPEAT_ORDER:
        required_min = max(1, discount.min_completed_orders)
        if completed_count < required_min:
            return (
                False,
                f"Repeat-order discount requires at least {required_min} completed order(s).",
                Decimal("0.00"),
            )
        if discount.max_completed_orders is not None and completed_count > discount.max_completed_orders:
            return False, "Your order tier exceeds this repeat-order offer.", Decimal("0.00")

    if discount.rule_type == Discount.RuleType.PROMOTIONAL:
        if completed_count < discount.min_completed_orders:
            return (
                False,
                f"Requires at least {discount.min_completed_orders} completed order(s).",
                Decimal("0.00"),
            )
        if discount.max_completed_orders is not None and completed_count > discount.max_completed_orders:
            return False, "You are no longer eligible for this promotional offer.", Decimal("0.00")

    active_qs = _active_usage_queryset(discount, exclude_order_id=exclude_order_id)
    if discount.total_usage_limit is not None and active_qs.count() >= discount.total_usage_limit:
        return False, "This discount has reached its maximum total redemptions.", Decimal("0.00")

    cust_used = active_qs.filter(customer=customer).count()
    if cust_used >= discount.per_customer_limit:
        return False, "You have already used this discount.", Decimal("0.00")

    if check_min_subtotal and subtotal < discount.min_order_amount:
        return (
            False,
            f"Minimum order subtotal of ₹{discount.min_order_amount} is required.",
            Decimal("0.00"),
        )

    savings = compute_discount_amount(discount, subtotal) if check_min_subtotal else Decimal("0.00")
    if check_min_subtotal and savings <= Decimal("0.00"):
        return False, "Order does not qualify for any discount savings.", Decimal("0.00")

    return True, "", savings


def serialize_discount_option(
    discount: Discount,
    *,
    savings: Decimal = Decimal("0.00"),
    is_best: bool = False,
    is_eligible: bool = True,
    ineligible_reason: str = "",
) -> dict:
    """Return customer-safe discount payload."""
    return {
        "id": discount.id,
        "name": discount.name,
        "promo_code": discount.promo_code,
        "description": discount.description,
        "rule_type": discount.rule_type,
        "discount_type": discount.discount_type,
        "discount_value": str(discount.discount_value),
        "min_order_amount": str(discount.min_order_amount),
        "max_discount_amount": str(discount.max_discount_amount)
        if discount.max_discount_amount is not None
        else None,
        "min_completed_orders": discount.min_completed_orders,
        "max_completed_orders": discount.max_completed_orders,
        "valid_from": discount.valid_from,
        "valid_until": discount.valid_until,
        "savings": str(savings),
        "is_best": is_best,
        "is_eligible": is_eligible,
        "ineligible_reason": ineligible_reason,
    }


def list_customer_discounts_for_profile(customer: Customer) -> list[dict]:
    """List currently active offers annotated with customer tier eligibility."""
    now = timezone.now()
    completed_count = get_completed_orders_count(customer)
    discounts = Discount.objects.filter(is_active=True, valid_from__lte=now, valid_until__gte=now)

    results = []
    for disc in discounts:
        eligible, reason, _ = check_discount_eligibility(
            discount=disc,
            customer=customer,
            subtotal=disc.min_order_amount,
            completed_count=completed_count,
            now=now,
            check_min_subtotal=False,
        )
        if eligible:
            results.append(
                serialize_discount_option(
                    disc,
                    is_eligible=True,
                    ineligible_reason="",
                )
            )
    return results


def evaluate_discounts_for_subtotal(
    *,
    customer: Customer,
    subtotal: Decimal,
    discount_id: int | None = None,
    promo_code: str | None = None,
    discount_ids: list | None = None,
    skip_discount: bool = False,
    exclude_order_id: int | None = None,
    lock_selected: bool = False,
) -> dict:
    """Evaluate eligible discounts and enforce single-best non-stackable discount selection."""
    if discount_ids is not None and len(discount_ids) > 1:
        raise ValidationError(
            {"discount": "Discount stacking is not allowed. Only one discount can be applied per order."}
        )
    if discount_ids is not None and len(discount_ids) == 1 and discount_id is None:
        discount_id = discount_ids[0]

    clean_promo = (promo_code or "").strip().upper()
    if discount_id is not None and clean_promo:
        raise ValidationError(
            {"discount": "Discount stacking is not allowed. Choose either one offer or one promo code."}
        )

    now = timezone.now()
    completed_count = get_completed_orders_count(customer)

    candidates = list(Discount.objects.all().order_by("id"))
    eligible_options = []

    for disc in candidates:
        ok, _reason, savings = check_discount_eligibility(
            discount=disc,
            customer=customer,
            subtotal=subtotal,
            completed_count=completed_count,
            now=now,
            exclude_order_id=exclude_order_id,
            check_min_subtotal=True,
        )
        if ok:
            eligible_options.append((disc, savings))

    eligible_options.sort(key=lambda pair: (-pair[1], pair[0].id))
    best_id = eligible_options[0][0].id if eligible_options else None

    serialized_eligible = [
        serialize_discount_option(
            disc,
            savings=savings,
            is_best=(disc.id == best_id),
            is_eligible=True,
        )
        for disc, savings in eligible_options
    ]

    selected_discount = None
    selected_savings = Decimal("0.00")

    if not skip_discount:
        if discount_id is not None or clean_promo:
            query = Discount.objects.select_for_update() if lock_selected else Discount.objects
            if discount_id is not None:
                target = query.filter(pk=discount_id).first()
            else:
                target = query.filter(promo_code__iexact=clean_promo).first()

            if not target:
                raise ValidationError({"discount": "The selected discount or promo code does not exist."})

            ok, reason, savings = check_discount_eligibility(
                discount=target,
                customer=customer,
                subtotal=subtotal,
                completed_count=completed_count,
                now=now,
                exclude_order_id=exclude_order_id,
                check_min_subtotal=True,
            )
            if not ok:
                raise ValidationError({"discount": reason})

            selected_discount = target
            selected_savings = savings
        elif eligible_options:
            top_discount, top_savings = eligible_options[0]
            if lock_selected:
                top_discount = Discount.objects.select_for_update().get(pk=top_discount.id)
                ok, reason, top_savings = check_discount_eligibility(
                    discount=top_discount,
                    customer=customer,
                    subtotal=subtotal,
                    completed_count=completed_count,
                    now=now,
                    exclude_order_id=exclude_order_id,
                    check_min_subtotal=True,
                )
                if not ok:
                    raise ValidationError({"discount": reason})
            selected_discount = top_discount
            selected_savings = top_savings

    net_amount = max(Decimal("0.00"), subtotal - selected_savings).quantize(Decimal("0.01"))
    applied_payload = (
        serialize_discount_option(
            selected_discount,
            savings=selected_savings,
            is_best=(selected_discount.id == best_id),
            is_eligible=True,
        )
        if selected_discount
        else None
    )

    return {
        "completed_orders_count": completed_count,
        "subtotal": str(subtotal.quantize(Decimal("0.01"))),
        "discount_amount": str(selected_savings),
        "net_amount": str(net_amount),
        "applied_discount": applied_payload,
        "applied_discount_obj": selected_discount,
        "applied_savings_decimal": selected_savings,
        "eligible_discounts": serialized_eligible,
    }


@transaction.atomic
def reserve_order_discount(*, order, customer: Customer, discount: Discount, discount_amount: Decimal):
    """Create APPLIED discount usage ledger entry and atomically increment usage count."""
    CustomerDiscountUsage.objects.create(
        customer=customer,
        discount=discount,
        order=order,
        discount_amount_applied=discount_amount,
        status=CustomerDiscountUsage.Status.APPLIED,
    )
    Discount.objects.filter(pk=discount.pk).update(
        current_usage_count=F("current_usage_count") + 1
    )


@transaction.atomic
def mark_order_discount_redeemed(order) -> None:
    """Mark an order's APPLIED discount usage as REDEEMED when kitchen accepts."""
    usage = (
        CustomerDiscountUsage.objects.select_for_update()
        .filter(order=order, status=CustomerDiscountUsage.Status.APPLIED)
        .first()
    )
    if usage:
        usage.status = CustomerDiscountUsage.Status.REDEEMED
        usage.save(update_fields=["status", "updated_at"])


@transaction.atomic
def release_order_discount(order) -> None:
    """Release an APPLIED or REDEEMED discount usage when order is cancelled or rejected."""
    usage = (
        CustomerDiscountUsage.objects.select_for_update()
        .select_related("discount")
        .filter(
            order=order,
            status__in=[
                CustomerDiscountUsage.Status.APPLIED,
                CustomerDiscountUsage.Status.REDEEMED,
            ],
        )
        .first()
    )
    if not usage:
        return
    Discount.objects.select_for_update().filter(pk=usage.discount_id).first()
    usage.status = CustomerDiscountUsage.Status.RELEASED
    usage.save(update_fields=["status", "updated_at"])
    Discount.objects.filter(pk=usage.discount_id, current_usage_count__gt=0).update(
        current_usage_count=F("current_usage_count") - 1
    )


@transaction.atomic
def sync_order_discount_on_edit(*, order, customer: Customer | None, new_subtotal: Decimal) -> None:
    """Re-validate or recalculate single best discount after a PENDING edit or item resolution."""
    if new_subtotal <= Decimal("0.00"):
        release_order_discount(order)
        order.applied_discount = None
        order.discount_amount = Decimal("0.00")
        order.net_amount = Decimal("0.00")
        return

    if not customer:
        order.discount_amount = Decimal("0.00")
        order.net_amount = new_subtotal
        return

    existing_usage = (
        CustomerDiscountUsage.objects.select_for_update()
        .select_related("discount")
        .filter(order=order)
        .first()
    )

    was_redeemed = bool(
        existing_usage and existing_usage.status == CustomerDiscountUsage.Status.REDEEMED
    )
    requested_id = None
    if existing_usage and existing_usage.status in (
        CustomerDiscountUsage.Status.APPLIED,
        CustomerDiscountUsage.Status.REDEEMED,
    ):
        # Keep currently selected discount if still eligible for the updated subtotal; otherwise fall back to best eligible.
        disc = Discount.objects.select_for_update().get(pk=existing_usage.discount_id)
        ok, _reason, savings = check_discount_eligibility(
            discount=disc,
            customer=customer,
            subtotal=new_subtotal,
            completed_count=get_completed_orders_count(customer),
            exclude_order_id=order.id,
        )
        if ok:
            order.applied_discount = disc
            order.discount_amount = savings
            order.net_amount = max(Decimal("0.00"), new_subtotal - savings).quantize(Decimal("0.01"))
            existing_usage.discount_amount_applied = savings
            existing_usage.save(update_fields=["discount_amount_applied", "updated_at"])
            return
        release_order_discount(order)
        order.applied_discount = None
        order.discount_amount = Decimal("0.00")

    eval_result = evaluate_discounts_for_subtotal(
        customer=customer,
        subtotal=new_subtotal,
        discount_id=requested_id,
        exclude_order_id=order.id,
        lock_selected=True,
    )
    next_disc = eval_result["applied_discount_obj"]
    next_savings = eval_result["applied_savings_decimal"]

    target_status = (
        CustomerDiscountUsage.Status.REDEEMED
        if was_redeemed
        else CustomerDiscountUsage.Status.APPLIED
    )

    if next_disc and next_savings > Decimal("0.00"):
        order.applied_discount = next_disc
        order.discount_amount = next_savings
        order.net_amount = max(Decimal("0.00"), new_subtotal - next_savings).quantize(Decimal("0.01"))
        if existing_usage:
            existing_usage.discount = next_disc
            existing_usage.discount_amount_applied = next_savings
            existing_usage.status = target_status
            existing_usage.save(update_fields=["discount", "discount_amount_applied", "status", "updated_at"])
            Discount.objects.filter(pk=next_disc.pk).update(
                current_usage_count=F("current_usage_count") + 1
            )
        else:
            CustomerDiscountUsage.objects.create(
                customer=customer,
                discount=next_disc,
                order=order,
                discount_amount_applied=next_savings,
                status=target_status,
            )
            Discount.objects.filter(pk=next_disc.pk).update(
                current_usage_count=F("current_usage_count") + 1
            )
    else:
        order.applied_discount = None
        order.discount_amount = Decimal("0.00")
        order.net_amount = new_subtotal
