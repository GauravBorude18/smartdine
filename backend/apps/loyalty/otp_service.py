"""Business services for OTP issuance, verification, and loyalty session tokens."""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, Throttled, ValidationError

from apps.tables.models import GuestSession

from .discount_service import (
    get_completed_orders_count,
    list_customer_discounts_for_profile,
)
from .models import Customer, CustomerNameAudit, CustomerPhoneVerification
from .sms_providers import get_otp_provider
from .validators import mask_mobile_number, normalize_indian_mobile, validate_full_name

OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60
LOYALTY_TOKEN_SALT = "smartdine.loyalty.session.v1"


def generate_otp_code() -> str:
    """Generate a cryptographically random 6-digit numeric OTP."""
    return f"{secrets.randbelow(900000) + 100000}"


def issue_loyalty_session_token(customer: Customer, guest_session: GuestSession) -> str:
    """Sign a tamper-proof loyalty session token bound to customer and guest session."""
    signer = signing.TimestampSigner(salt=LOYALTY_TOKEN_SALT)
    return signer.sign_object(
        {
            "cid": customer.id,
            "gst": guest_session.session_token,
        }
    )


def validate_loyalty_session_token(
    token: str | None,
    guest_session: GuestSession,
) -> Customer:
    """Validate X-Loyalty-Session header against signature, expiry, and guest session."""
    if not token or not token.strip():
        raise NotAuthenticated("Mobile OTP verification is required before placing an order.")

    max_age = getattr(settings, "GUEST_SESSION_TTL_HOURS", 6) * 3600
    signer = signing.TimestampSigner(salt=LOYALTY_TOKEN_SALT)
    try:
        payload = signer.unsign_object(token.strip(), max_age=max_age)
    except signing.SignatureExpired as exc:
        raise NotAuthenticated("Loyalty verification has expired. Please verify OTP again.") from exc
    except signing.BadSignature as exc:
        raise NotAuthenticated("Invalid loyalty verification token.") from exc

    if payload.get("gst") != guest_session.session_token:
        raise PermissionDenied("Loyalty session does not belong to this table guest session.")

    customer = Customer.objects.filter(pk=payload.get("cid"), is_phone_verified=True).first()
    if not customer:
        raise NotAuthenticated("Verified customer profile was not found.")
    return customer


def send_customer_otp(mobile_number: str, guest_session: GuestSession) -> dict:
    """Create a fresh hashed OTP challenge and send via configured SMS/console provider."""
    canonical = normalize_indian_mobile(mobile_number)
    now = timezone.now()

    recent = (
        CustomerPhoneVerification.objects.filter(
            mobile_number=canonical,
            created_at__gt=now - timedelta(seconds=OTP_RESEND_COOLDOWN_SECONDS),
        )
        .order_by("-created_at")
        .first()
    )
    if recent:
        elapsed = (now - recent.created_at).total_seconds()
        wait_seconds = max(1, int(OTP_RESEND_COOLDOWN_SECONDS - elapsed))
        raise Throttled(
            wait=wait_seconds,
            detail=f"Please wait {wait_seconds} seconds before requesting another OTP.",
        )

    otp = generate_otp_code()
    with transaction.atomic():
        CustomerPhoneVerification.objects.filter(
            mobile_number=canonical,
            guest_session_token=guest_session.session_token,
            is_verified=False,
        ).update(expires_at=now)

        CustomerPhoneVerification.objects.create(
            mobile_number=canonical,
            guest_session_token=guest_session.session_token,
            otp_hash=make_password(otp),
            expires_at=now + timedelta(minutes=OTP_EXPIRY_MINUTES),
        )

    get_otp_provider().send_otp(canonical, otp)

    response_payload = {
        "detail": "OTP sent successfully.",
        "masked_mobile": mask_mobile_number(canonical),
        "expires_in_seconds": OTP_EXPIRY_MINUTES * 60,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
    }
    provider_name = getattr(settings, "OTP_PROVIDER", "console").strip().lower()
    if settings.DEBUG and provider_name == "console":
        response_payload["dev_otp"] = otp
    return response_payload


def _resolve_or_merge_customer_by_mobile(canonical: str) -> Customer | None:
    """Look up existing Customer across canonical/legacy mobile variants and merge any duplicates safely."""
    from apps.billing.models import Invoice, Payment
    from apps.orders.models import Order

    from .models import CustomerDiscountUsage, RewardTransaction

    digits10 = canonical[-10:]
    variants = list({canonical, digits10, f"91{digits10}", f"0{digits10}", f"+91 {digits10}"})
    matches = list(Customer.objects.select_for_update().filter(mobile_number__in=variants).order_by("id"))
    if not matches:
        return None

    # Prefer existing record that already uses canonical +91 format and is verified; fall back to oldest.
    matches.sort(key=lambda c: (0 if c.mobile_number == canonical else 1, 0 if c.is_phone_verified else 1, c.id))
    primary = matches[0]
    duplicates = matches[1:]

    for dup in duplicates:
        Order.objects.filter(customer=dup).update(customer=primary)
        Invoice.objects.filter(customer=dup).update(customer=primary)
        Payment.objects.filter(customer=dup).update(customer=primary)
        CustomerDiscountUsage.objects.filter(customer=dup).update(customer=primary)
        CustomerNameAudit.objects.filter(customer=dup).update(customer=primary)
        RewardTransaction.objects.filter(customer=dup).update(customer=primary)
        if not primary.full_name and dup.full_name:
            primary.full_name = dup.full_name
        dup.delete()

    if primary.mobile_number != canonical:
        primary.mobile_number = canonical
        primary.save(update_fields=["mobile_number", "updated_at"])

    return primary


def verify_customer_otp(
    mobile_number: str,
    otp: str,
    guest_session: GuestSession,
    full_name: str | None = None,
) -> dict:
    """Verify OTP, load returning customer by mobile (cross-table), or create first-time customer."""
    canonical = normalize_indian_mobile(mobile_number)
    cleaned_otp = (otp or "").strip()
    if not cleaned_otp.isdigit() or len(cleaned_otp) != 6:
        raise ValidationError({"otp": "Enter the 6-digit numeric OTP."})

    verification = (
        CustomerPhoneVerification.objects.filter(
            mobile_number=canonical,
            guest_session_token=guest_session.session_token,
            is_verified=False,
        )
        .order_by("-created_at")
        .first()
    )
    if not verification:
        raise ValidationError({"otp": "No active OTP request found. Please request a new OTP."})

    now = timezone.now()
    if verification.expires_at <= now:
        raise ValidationError({"otp": "OTP has expired. Please request a new OTP."})

    if verification.attempts >= OTP_MAX_ATTEMPTS:
        raise ValidationError(
            {"otp": "Maximum OTP verification attempts exceeded. Please request a new OTP."}
        )

    if not check_password(cleaned_otp, verification.otp_hash):
        verification.attempts += 1
        verification.save(update_fields=["attempts"])
        remaining = max(0, OTP_MAX_ATTEMPTS - verification.attempts)
        raise ValidationError(
            {"otp": f"Invalid OTP. {remaining} attempt(s) remaining."}
        )

    with transaction.atomic():
        verification.is_verified = True
        verification.save(update_fields=["is_verified"])

        existing_customer = _resolve_or_merge_customer_by_mobile(canonical)
        is_returning = existing_customer is not None

        if is_returning:
            customer = existing_customer
            customer.is_phone_verified = True
            customer.last_visit_at = now
            customer.save(update_fields=["is_phone_verified", "last_visit_at", "updated_at"])
        else:
            cleaned_name = (full_name or "").strip()
            if not cleaned_name:
                raise ValidationError(
                    {
                        "full_name": "Full name is required for first-time customers.",
                        "requires_name": True,
                    }
                )
            cleaned_name = validate_full_name(cleaned_name)
            try:
                with transaction.atomic():
                    customer = Customer.objects.create(
                        mobile_number=canonical,
                        full_name=cleaned_name,
                        is_phone_verified=True,
                        first_verified_at=now,
                        last_visit_at=now,
                    )
            except IntegrityError:
                customer = Customer.objects.get(mobile_number=canonical)
                is_returning = True
                customer.is_phone_verified = True
                customer.last_visit_at = now
                customer.save(update_fields=["is_phone_verified", "last_visit_at", "updated_at"])

    from .rewards_service import get_customer_reward_summary

    loyalty_token = issue_loyalty_session_token(customer, guest_session)
    completed_count = get_completed_orders_count(customer)
    return {
        "loyalty_session_token": loyalty_token,
        "is_returning": is_returning,
        "customer": {
            "id": customer.id,
            "full_name": customer.full_name,
            "masked_mobile": mask_mobile_number(customer.mobile_number),
            "is_phone_verified": customer.is_phone_verified,
            "orders_count": customer.orders.count(),
            "completed_orders_count": completed_count,
        },
        "eligible_discounts": list_customer_discounts_for_profile(customer),
        "reward_summary": get_customer_reward_summary(customer),
    }


def update_customer_profile_name(
    customer: Customer,
    guest_session: GuestSession,
    raw_full_name: str,
) -> Customer:
    """Update verified customer's full_name, log audit record, and sync PENDING orders."""
    from apps.orders.models import Order

    clean_name = validate_full_name(raw_full_name)
    if clean_name == customer.full_name:
        return customer

    with transaction.atomic():
        old_name = customer.full_name
        customer.full_name = clean_name
        customer.save(update_fields=["full_name", "updated_at"])
        CustomerNameAudit.objects.create(
            customer=customer,
            old_name=old_name,
            new_name=clean_name,
        )
        Order.objects.filter(
            customer=customer,
            guest_session_token=guest_session.session_token,
            status=Order.Status.PENDING,
        ).update(customer_name=clean_name)

    return customer
