"""Serializers for Waiter service requests, payment inquiries, complaints, cleaning logs, and audits."""

from rest_framework import serializers

from .models import (
    Complaint,
    CustomerServiceRequest,
    PaymentInquiry,
    StaffAuditLog,
    TableCleaningLog,
)


class CustomerServiceRequestSerializer(serializers.ModelSerializer):
    """Read serializer for customer table support requests."""

    table_number = serializers.CharField(source="table.table_number", read_only=True)
    order_number = serializers.SerializerMethodField()
    request_type_label = serializers.CharField(source="get_request_type_display", read_only=True)
    handled_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CustomerServiceRequest
        fields = (
            "id",
            "table",
            "table_number",
            "order",
            "order_number",
            "customer_name",
            "request_type",
            "request_type_label",
            "message",
            "status",
            "resolution_notes",
            "handled_by",
            "handled_by_name",
            "resolved_at",
            "created_at",
            "updated_at",
        )

    def get_order_number(self, obj) -> str | None:
        return obj.order.order_number if obj.order else None

    def get_handled_by_name(self, obj) -> str | None:
        return obj.handled_by.full_name if obj.handled_by else None


class CustomerServiceRequestCreateSerializer(serializers.Serializer):
    """Create customer service request either by Waiter (table_id) or Customer (qr_token)."""

    table_id = serializers.IntegerField(min_value=1, required=False)
    qr_token = serializers.CharField(max_length=64, required=False, allow_blank=True)
    order_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    request_type = serializers.ChoiceField(choices=CustomerServiceRequest.RequestType.choices)
    message = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class CustomerServiceRequestUpdateSerializer(serializers.Serializer):
    """Update resolution status & notes for a service request."""

    status = serializers.ChoiceField(choices=CustomerServiceRequest.Status.choices)
    resolution_notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PaymentInquirySerializer(serializers.ModelSerializer):
    """Audit serializer for Waiter table payment checks."""

    table_number = serializers.CharField(source="table.table_number", read_only=True)
    invoice_number = serializers.SerializerMethodField()
    order_number = serializers.SerializerMethodField()
    waiter_name = serializers.CharField(source="waiter.full_name", read_only=True)
    admin_reviewed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PaymentInquiry
        fields = (
            "id",
            "table",
            "table_number",
            "invoice",
            "invoice_number",
            "order",
            "order_number",
            "waiter",
            "waiter_name",
            "customer_response",
            "gateway_status_snapshot",
            "notes",
            "notified_admin",
            "admin_reviewed_by",
            "admin_reviewed_by_name",
            "admin_reviewed_at",
            "created_at",
        )

    def get_invoice_number(self, obj) -> str | None:
        return obj.invoice.invoice_number if obj.invoice else None

    def get_order_number(self, obj) -> str | None:
        return obj.order.order_number if obj.order else None

    def get_admin_reviewed_by_name(self, obj) -> str | None:
        return obj.admin_reviewed_by.full_name if obj.admin_reviewed_by else None


class PaymentInquiryCreateSerializer(serializers.Serializer):
    """Payload for Waiter recording a table payment inquiry."""

    table_id = serializers.IntegerField(min_value=1)
    invoice_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    order_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    customer_response = serializers.ChoiceField(choices=PaymentInquiry.CustomerResponse.choices)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    notify_admin = serializers.BooleanField(required=False, default=False)


class ComplaintSerializer(serializers.ModelSerializer):
    """Full complaint serializer shared between Waiter and Admin dashboards."""

    table_number = serializers.CharField(source="table.table_number", read_only=True)
    order_number = serializers.SerializerMethodField()
    raised_by_name = serializers.CharField(source="raised_by.full_name", read_only=True)
    assigned_admin_name = serializers.SerializerMethodField()
    resolved_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Complaint
        fields = (
            "id",
            "complaint_number",
            "table",
            "table_number",
            "order",
            "order_number",
            "raised_by",
            "raised_by_name",
            "assigned_admin",
            "assigned_admin_name",
            "category",
            "priority",
            "status",
            "title",
            "description",
            "waiter_notes",
            "admin_instructions",
            "resolution_action",
            "resolved_by",
            "resolved_by_name",
            "escalated_at",
            "resolved_at",
            "created_at",
            "updated_at",
        )

    def get_order_number(self, obj) -> str | None:
        return obj.order.order_number if obj.order else None

    def get_assigned_admin_name(self, obj) -> str | None:
        return obj.assigned_admin.full_name if obj.assigned_admin else None

    def get_resolved_by_name(self, obj) -> str | None:
        return obj.resolved_by.full_name if obj.resolved_by else None


class ComplaintCreateSerializer(serializers.Serializer):
    """Payload for Waiter creating a complaint (optionally escalated to Admin)."""

    table_id = serializers.IntegerField(min_value=1)
    order_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    category = serializers.ChoiceField(choices=Complaint.Category.choices)
    priority = serializers.ChoiceField(choices=Complaint.Priority.choices, default=Complaint.Priority.MEDIUM)
    title = serializers.CharField(max_length=150)
    description = serializers.CharField(max_length=2000)
    waiter_notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    escalate_to_admin = serializers.BooleanField(required=False, default=False)


class ComplaintWaiterUpdateSerializer(serializers.Serializer):
    """Waiter update for minor resolution or escalation to Admin."""

    status = serializers.ChoiceField(
        choices=[
            Complaint.Status.IN_PROGRESS,
            Complaint.Status.ESCALATED,
            Complaint.Status.RESOLVED,
        ],
        required=False,
    )
    waiter_notes = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class ComplaintAdminUpdateSerializer(serializers.Serializer):
    """Admin review payload for assigning priority, instructions, approvals, and final resolution."""

    priority = serializers.ChoiceField(choices=Complaint.Priority.choices, required=False)
    status = serializers.ChoiceField(
        choices=[
            Complaint.Status.IN_PROGRESS,
            Complaint.Status.ESCALATED,
            Complaint.Status.RESOLVED,
        ],
        required=False,
    )
    admin_instructions = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    resolution_action = serializers.ChoiceField(choices=Complaint.ResolutionAction.choices, required=False)


class TableCleaningLogSerializer(serializers.ModelSerializer):
    """Audit serializer for table cleaning cycles."""

    table_number = serializers.CharField(source="table.table_number", read_only=True)
    waiter_name = serializers.CharField(source="waiter.full_name", read_only=True)

    class Meta:
        model = TableCleaningLog
        fields = (
            "id",
            "table",
            "table_number",
            "waiter",
            "waiter_name",
            "status",
            "notes",
            "started_at",
            "completed_at",
        )


class TableCleaningActionSerializer(serializers.Serializer):
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class StaffAuditLogSerializer(serializers.ModelSerializer):
    """Read-only Admin audit trail serializer."""

    actor_name = serializers.SerializerMethodField()
    table_number = serializers.SerializerMethodField()
    order_number = serializers.SerializerMethodField()

    class Meta:
        model = StaffAuditLog
        fields = (
            "id",
            "actor",
            "actor_name",
            "actor_role",
            "action",
            "table",
            "table_number",
            "order",
            "order_number",
            "details",
            "created_at",
        )

    def get_actor_name(self, obj) -> str | None:
        return obj.actor.full_name if obj.actor else None

    def get_table_number(self, obj) -> str | None:
        return obj.table.table_number if obj.table else None

    def get_order_number(self, obj) -> str | None:
        return obj.order.order_number if obj.order else None
