"""Custom User model and manager for SmartDine staff authentication."""

from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class SmartDineUserManager(UserManager):
    """Custom manager ensuring superusers always receive the ADMIN role."""

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.ADMIN)
        extra_fields.setdefault("full_name", username)
        return super().create_superuser(username, email=email, password=password, **extra_fields)


class User(AbstractUser):
    """Staff and Admin user model with explicit role-based access control."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        WAITER = "WAITER", "Waiter"
        KITCHEN = "KITCHEN", "Kitchen Staff"

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.KITCHEN,
        db_index=True,
    )
    phone = models.CharField(max_length=20, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = SmartDineUserManager()

    REQUIRED_FIELDS = ["email", "full_name"]

    class Meta:
        db_table = "accounts_user"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.role})"
