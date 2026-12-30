"""Validators and normalizers for Indian customer mobile numbers and names."""

import re

from rest_framework.exceptions import ValidationError

INDIAN_MOBILE_REGEX = re.compile(r"^(?:\+91|91)?([6-9]\d{9})$")


def normalize_indian_mobile(raw_mobile: str) -> str:
    """Normalize a 10-digit Indian mobile number to canonical +91XXXXXXXXXX format."""
    if not raw_mobile or not isinstance(raw_mobile, str):
        raise ValidationError({"mobile_number": "Enter a valid 10-digit Indian mobile number."})

    cleaned = re.sub(r"[\s\-()]+", "", raw_mobile.strip())
    match = INDIAN_MOBILE_REGEX.match(cleaned)
    if not match:
        raise ValidationError(
            {"mobile_number": "Enter a valid 10-digit Indian mobile number starting with 6-9."}
        )
    return f"+91{match.group(1)}"


def mask_mobile_number(canonical_mobile: str) -> str:
    """Mask mobile number for safe display (e.g., +91******3210)."""
    if len(canonical_mobile) < 4:
        return canonical_mobile
    prefix = canonical_mobile[:3] if canonical_mobile.startswith("+91") else ""
    return f"{prefix}******{canonical_mobile[-4:]}"


def validate_full_name(raw_name: str | None) -> str:
    """Validate customer full name (required for first-time registration and edits)."""
    cleaned = (raw_name or "").strip()
    if len(cleaned) < 2:
        raise ValidationError({"full_name": "Full name must be at least 2 characters long."})
    if len(cleaned) > 100:
        raise ValidationError({"full_name": "Full name cannot exceed 100 characters."})
    return cleaned
