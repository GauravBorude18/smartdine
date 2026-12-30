"""Models for Waiter Customer Support, Payment Inquiries, Complaints/Escalations, Table Cleaning & Audits."""

from django.conf import settings
from django.db import models

from apps.billing.models import Invoice
from apps.orders.models import Order
from apps.tables.models import RestaurantTable


class CustomerServiceRequest(models.Model):
    """Customer table support request handled by the assigned Waiter."""

    class RequestType(models.TextChoices):
        WATER = "WATER", "Water Request"
        EXTRA_FOOD = "EXTRA_FOOD", "Extra Food Request"
        ADDITIONAL_ITEM = "ADDITIONAL_ITEM", "Additional Item Request"
        FOOD_QUALITY = "FOOD_QUALITY", "Food Quality Complaint"
        WRONG_ORDER = "WRONG_ORDER", "Wrong Order Complaint"
        ORDER_DELAY = "ORDER_DELAY", "Order Delay Complaint"
        GENERAL_ASSISTANCE = "GENERAL_ASSISTANCE", "General Customer Assistance"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        RESOLVED = "RESOLVED", "Resolved"

    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="service_requests",
    )
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_requests",
    )
    guest_session_token = models.CharField(max_length=64, blank=True, default="", db_index=True)
    customer_name = models.CharField(max_length=100, blank=True, default="Guest")
    request_type = models.CharField(
        max_length=30,
        choices=RequestType.choices,
        default=RequestType.GENERAL_ASSISTANCE,
        db_index=True,
    )
    message = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    resolution_notes = models.TextField(blank=True, default="")
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="handled_service_requests",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "waiter_service_request"
        ordering = ["-created_at"]


class PaymentInquiry(models.Model):
    """Waiter payment check record at table without granting Waiter direct PAID verification rights."""

    class CustomerResponse(models.TextChoices):
        CASH_READY = "CASH_READY", "Customer Paying Cash"
        ONLINE_PAID = "ONLINE_PAID", "Customer Claims Digital Payment Done"
        STILL_PENDING = "STILL_PENDING", "Customer Still Completing Payment"
        ISSUE = "ISSUE", "Payment Issue / Discrepancy"

    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="payment_inquiries",
    )
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_inquiries",
    )
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payment_inquiries",
    )
    waiter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_payment_inquiries",
    )
    customer_response = models.CharField(
        max_length=25,
        choices=CustomerResponse.choices,
        default=CustomerResponse.STILL_PENDING,
    )
    gateway_status_snapshot = models.CharField(max_length=40, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    notified_admin = models.BooleanField(default=False, db_index=True)
    admin_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_payment_inquiries",
    )
    admin_reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "waiter_payment_inquiry"
        ordering = ["-created_at"]


class Complaint(models.Model):
    """Customer/Waiter complaint with Admin escalation, priority, approval instructions, and audit timestamps."""

    class Category(models.TextChoices):
        FOOD_QUALITY = "FOOD_QUALITY", "Food Quality"
        WRONG_ORDER = "WRONG_ORDER", "Wrong Order"
        PAYMENT_ISSUE = "PAYMENT_ISSUE", "Payment Issue"
        ORDER_DELAY = "ORDER_DELAY", "Order Delay"
        CUSTOMER_COMPLAINT = "CUSTOMER_COMPLAINT", "Customer Complaint"
        TECHNICAL_ISSUE = "TECHNICAL_ISSUE", "Technical Issue"
        REFUND_REQUEST = "REFUND_REQUEST", "Refund Request"
        OTHER = "OTHER", "Other"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        ESCALATED = "ESCALATED", "Escalated to Admin"
        RESOLVED = "RESOLVED", "Resolved"

    class ResolutionAction(models.TextChoices):
        NONE = "NONE", "None"
        RESOLVED_MINOR = "RESOLVED_MINOR", "Resolved by Waiter"
        REPLACEMENT_APPROVED = "REPLACEMENT_APPROVED", "Replacement Approved"
        REFUND_APPROVED = "REFUND_APPROVED", "Refund Approved"
        OTHER = "OTHER", "Other Admin Action"

    complaint_number = models.CharField(max_length=32, unique=True)
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="complaints",
    )
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="complaints",
    )
    raised_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="raised_complaints",
    )
    assigned_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_complaints",
    )
    category = models.CharField(
        max_length=25,
        choices=Category.choices,
        default=Category.CUSTOMER_COMPLAINT,
        db_index=True,
    )
    priority = models.CharField(
        max_length=15,
        choices=Priority.choices,
        default=Priority.MEDIUM,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    title = models.CharField(max_length=150)
    description = models.TextField()
    waiter_notes = models.TextField(blank=True, default="")
    admin_instructions = models.TextField(blank=True, default="")
    resolution_action = models.CharField(
        max_length=30,
        choices=ResolutionAction.choices,
        default=ResolutionAction.NONE,
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_complaints",
    )
    escalated_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "waiter_complaint"
        ordering = ["-created_at"]


class TableCleaningLog(models.Model):
    """History of Waiter table cleaning cycles and availability readiness verification."""

    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting for Cleaning"
        CLEANING = "CLEANING", "Cleaning In Progress"
        COMPLETED = "COMPLETED", "Cleaning Completed"

    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="cleaning_logs",
    )
    waiter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="table_cleaning_logs",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CLEANING,
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "waiter_table_cleaning_log"
        ordering = ["-started_at"]


class StaffAuditLog(models.Model):
    """Immutable audit log of Waiter, Kitchen, and Admin operational actions."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff_audit_logs",
    )
    actor_role = models.CharField(max_length=20, blank=True, default="")
    action = models.CharField(max_length=50, db_index=True)
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff_audit_logs",
    )
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff_audit_logs",
    )
    details = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "waiter_staff_audit_log"
        ordering = ["-created_at"]
