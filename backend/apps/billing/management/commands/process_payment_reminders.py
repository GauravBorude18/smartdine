"""Management command to evaluate and emit unpaid invoice payment reminders (30m -> 1h -> hourly)."""

from django.core.management.base import BaseCommand

from apps.billing.reminder_service import evaluate_and_create_due_reminders


class Command(BaseCommand):
    help = "Evaluate unpaid SERVED invoices and create due 30m/1h/hourly reminders."

    def handle(self, *args, **options):
        created = evaluate_and_create_due_reminders()
        self.stdout.write(
            self.style.SUCCESS(f"Processed payment reminders: {len(created)} new reminder(s) created.")
        )
