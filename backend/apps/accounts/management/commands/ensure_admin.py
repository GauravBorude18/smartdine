"""Idempotent initial Admin bootstrap command driven by environment variables (safe for PaaS without SSH shell)."""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create initial ADMIN user from INITIAL_ADMIN_* env vars only if no ADMIN exists yet."

    def handle(self, *args, **options):
        User = get_user_model()
        if User.objects.filter(role=User.Role.ADMIN).exists():
            self.stdout.write("Admin account already exists; skipping ensure_admin.")
            return

        username = (os.getenv("INITIAL_ADMIN_USERNAME") or "").strip()
        email = (os.getenv("INITIAL_ADMIN_EMAIL") or "").strip()
        password = os.getenv("INITIAL_ADMIN_PASSWORD") or ""
        full_name = (os.getenv("INITIAL_ADMIN_FULL_NAME") or "SmartDine Admin").strip()

        if not username or not email or not password:
            self.stdout.write(
                "INITIAL_ADMIN_USERNAME/EMAIL/PASSWORD not configured; skipping automatic admin creation."
            )
            return

        User.objects.create_superuser(
            username=username,
            email=email,
            password=password,
            full_name=full_name,
            role=User.Role.ADMIN,
        )
        self.stdout.write(self.style.SUCCESS(f"Initial ADMIN user '{username}' created successfully."))
