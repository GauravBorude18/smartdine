"""QR code generation, rotation, and guest-session lifecycle services."""

from datetime import timedelta
from io import BytesIO

import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image, ImageDraw
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, ValidationError

from .models import (
    GuestSession,
    RestaurantTable,
    generate_guest_session_token,
    generate_qr_token,
)


def generate_table_qr_image(table: RestaurantTable) -> None:
    """Generate a high-contrast QR code PNG encoding the table's unique menu URL."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(table.qr_url)
    qr.make(fit=True)

    qr_img = qr.make_image(fill_color="#0f172a", back_color="white").convert("RGB")
    width, height = qr_img.size
    banner_height = 48
    canvas = Image.new("RGB", (width, height + banner_height), "white")
    canvas.paste(qr_img, (0, 0))

    draw = ImageDraw.Draw(canvas)
    label = f"SmartDine • Table {table.table_number}"
    bbox = draw.textbbox((0, 0), label)
    text_width = bbox[2] - bbox[0]
    text_x = max(8, (width - text_width) // 2)
    text_y = height + 12
    draw.text((text_x, text_y), label, fill="#0f172a")

    buffer = BytesIO()
    canvas.save(buffer, format="PNG")
    buffer.seek(0)

    if table.qr_code_image:
        table.qr_code_image.delete(save=False)

    filename = f"table_{table.id}_{table.qr_token[:8]}.png"
    table.qr_code_image.save(filename, ContentFile(buffer.getvalue()), save=False)
    table.save(update_fields=["qr_code_image", "updated_at"])


def regenerate_table_qr(table: RestaurantTable) -> None:
    """Rotate qr_token, invalidate old guest sessions on that table, and rebuild QR PNG."""
    table.qr_token = generate_qr_token()
    table.save(update_fields=["qr_token", "updated_at"])
    table.guest_sessions.filter(is_active=True).update(is_active=False)
    generate_table_qr_image(table)


def create_or_validate_guest_session(
    table: RestaurantTable,
    existing_token: str | None = None,
) -> GuestSession:
    """Issue a new GuestSession or reuse one bound to this active table if unexpired."""
    if not table.is_active or table.status == RestaurantTable.Status.INACTIVE:
        raise ValidationError({"qr_token": "This table is currently inactive."})

    ttl_hours = getattr(settings, "GUEST_SESSION_TTL_HOURS", 6)
    new_expiry = timezone.now() + timedelta(hours=ttl_hours)

    if existing_token:
        cleaned = existing_token.strip()
        session = (
            GuestSession.objects.select_related("table")
            .filter(session_token=cleaned)
            .first()
        )
        if session and session.table_id == table.id and session.is_valid():
            session.expires_at = new_expiry
            session.save(update_fields=["expires_at", "last_seen_at"])
            return session

    return GuestSession.objects.create(
        table=table,
        session_token=generate_guest_session_token(),
        expires_at=new_expiry,
    )


def validate_guest_session_token(
    session_token: str | None,
    expected_qr_token: str | None = None,
) -> GuestSession:
    """Validate guest session existence, active status, expiry, and table ownership."""
    if not session_token or not session_token.strip():
        raise NotAuthenticated("Valid X-Guest-Session header is required.")

    session = (
        GuestSession.objects.select_related("table")
        .filter(session_token=session_token.strip())
        .first()
    )
    if not session:
        raise NotAuthenticated("Invalid guest session token.")
    if not session.is_active or session.expires_at <= timezone.now():
        raise NotAuthenticated("Guest session has expired or been revoked.")
    if not session.table.is_active or session.table.status == RestaurantTable.Status.INACTIVE:
        raise PermissionDenied("The table associated with this guest session is inactive.")
    if expected_qr_token and session.table.qr_token != expected_qr_token:
        raise PermissionDenied("Guest session does not belong to this table.")

    return session
