"""RestaurantTable and GuestSession models with cryptographically secure tokens."""

import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


def generate_qr_token() -> str:
    """Generate a cryptographically secure URL-safe QR token using Python's secrets."""
    return secrets.token_urlsafe(24)


def generate_guest_session_token() -> str:
    """Generate a cryptographically secure guest session token separate from qr_token."""
    return secrets.token_hex(32)


class RestaurantTable(models.Model):
    """Represents a physical dining table with a unique QR ordering token."""

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        OCCUPIED = "OCCUPIED", "Occupied"
        RESERVED = "RESERVED", "Reserved"
        WAITING_CLEANING = "WAITING_CLEANING", "Waiting for Cleaning"
        CLEANING = "CLEANING", "Cleaning"
        INACTIVE = "INACTIVE", "Inactive"

    class CleaningStatus(models.TextChoices):
        NONE = "NONE", "Not Required"
        WAITING = "WAITING", "Waiting for Cleaning"
        CLEANING = "CLEANING", "Cleaning In Progress"
        COMPLETED = "COMPLETED", "Cleaning Completed"

    table_number = models.CharField(max_length=20, unique=True)
    capacity = models.PositiveIntegerField(default=4)
    assigned_waiter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tables",
    )
    cleaning_status = models.CharField(
        max_length=20,
        choices=CleaningStatus.choices,
        default=CleaningStatus.NONE,
        db_index=True,
    )
    last_cleaned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cleaned_tables",
    )
    last_cleaned_at = models.DateTimeField(null=True, blank=True)
    qr_token = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
        db_index=True,
        default=generate_qr_token,
    )
    qr_code_image = models.ImageField(upload_to="qr_codes/", blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tables_restaurant_table"
        ordering = ["table_number"]

    def __str__(self) -> str:
        return f"Table {self.table_number} ({self.status})"

    @property
    def qr_path(self) -> str:
        return f"/m/{self.qr_token}"

    @property
    def qr_url(self) -> str:
        base = settings.FRONTEND_BASE_URL.rstrip("/")
        return f"{base}{self.qr_path}"


class GuestSession(models.Model):
    """Table-scoped guest session with expiry, kept independent from QR and loyalty tokens."""

    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="guest_sessions",
    )
    session_token = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
        db_index=True,
        default=generate_guest_session_token,
    )
    is_active = models.BooleanField(default=True)
    expires_at = models.DateTimeField(db_index=True)
    last_seen_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tables_guest_session"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"GuestSession(Table {self.table.table_number}, active={self.is_active})"

    def is_valid(self) -> bool:
        return (
            self.is_active
            and self.table.is_active
            and self.table.status != RestaurantTable.Status.INACTIVE
            and self.expires_at > timezone.now()
        )
