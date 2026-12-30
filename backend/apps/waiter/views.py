"""Views for Waiter dashboard, customer service requests, payment inquiries, complaints, cleaning & Admin overview."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.permissions import IsAdminRole, IsWaiterOrAdmin, IsWaiterRole
from apps.loyalty.otp_service import validate_loyalty_session_token
from apps.orders.models import Order
from apps.orders.serializers import AdminOrderSerializer, KitchenOrderSerializer
from apps.tables.models import GuestSession, RestaurantTable
from apps.tables.serializers import RestaurantTableSerializer
from apps.tables.services import validate_guest_session_token

from .models import (
    Complaint,
    CustomerServiceRequest,
    PaymentInquiry,
    StaffAuditLog,
    TableCleaningLog,
)
from .serializers import (
    ComplaintAdminUpdateSerializer,
    ComplaintCreateSerializer,
    ComplaintSerializer,
    ComplaintWaiterUpdateSerializer,
    CustomerServiceRequestCreateSerializer,
    CustomerServiceRequestSerializer,
    CustomerServiceRequestUpdateSerializer,
    PaymentInquiryCreateSerializer,
    PaymentInquirySerializer,
    StaffAuditLogSerializer,
    TableCleaningActionSerializer,
    TableCleaningLogSerializer,
)
from .services import (
    complete_table_cleaning,
    create_complaint,
    create_service_request,
    get_waiter_dashboard_snapshot,
    mark_order_served_by_waiter,
    record_payment_inquiry,
    start_table_cleaning,
    update_complaint_by_admin,
    update_complaint_by_waiter,
    update_service_request,
)


class WaiterDashboardView(APIView):
    """GET: Full real-time dashboard snapshot scoped strictly to the authenticated Waiter's tables."""

    permission_classes = [IsWaiterRole]

    def get(self, request):
        snapshot = get_waiter_dashboard_snapshot(request.user)
        return Response(snapshot, status=status.HTTP_200_OK)


class WaiterServeOrderView(APIView):
    """POST: Assigned Waiter marks a READY order as SERVED with served_by + served_at."""

    permission_classes = [IsWaiterRole]

    def post(self, request, order_id: int):
        order = mark_order_served_by_waiter(order_id=order_id, waiter_user=request.user)
        return Response(
            {
                "detail": f"Order {order.order_number} marked as SERVED.",
                "order": KitchenOrderSerializer(order).data,
            },
            status=status.HTTP_200_OK,
        )


class WaiterServiceRequestListCreateView(APIView):
    """GET/POST: Waiter or Admin manages customer support requests on assigned/all tables."""

    permission_classes = [IsWaiterOrAdmin]

    def get(self, request):
        qs = CustomerServiceRequest.objects.select_related("table", "order", "handled_by").all()
        if request.user.role == User.Role.WAITER:
            qs = qs.filter(table__assigned_waiter=request.user)
        status_filter = (request.query_params.get("status") or "").strip().upper()
        if status_filter:
            qs = qs.filter(status=status_filter)
        table_id = (request.query_params.get("table_id") or "").strip()
        if table_id.isdigit():
            qs = qs.filter(table_id=int(table_id))
        return Response(CustomerServiceRequestSerializer(qs[:100], many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CustomerServiceRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        table_id = data.get("table_id")
        if not table_id:
            return Response({"table_id": ["table_id is required."]}, status=status.HTTP_400_BAD_REQUEST)
        table = get_object_or_404(RestaurantTable, pk=table_id, is_active=True)

        latest_order = Order.objects.filter(table=table).order_by("-created_at").first()
        active_session = (
            GuestSession.objects.filter(table=table, is_active=True, expires_at__gt=timezone.now())
            .order_by("-created_at")
            .first()
        )
        cust_name = (
            latest_order.customer_name
            if latest_order and latest_order.guest_session_token == (active_session.session_token if active_session else "")
            else "Guest"
        )
        req = create_service_request(
            table=table,
            request_type=data["request_type"],
            message=data.get("message", ""),
            order_id=data.get("order_id"),
            guest_session_token=active_session.session_token if active_session else "",
            customer_name=cust_name,
            actor=request.user,
        )
        return Response(CustomerServiceRequestSerializer(req).data, status=status.HTTP_201_CREATED)


class WaiterServiceRequestDetailView(APIView):
    """PATCH: Update resolution status and notes for a customer service request."""

    permission_classes = [IsWaiterOrAdmin]

    def patch(self, request, pk: int):
        serializer = CustomerServiceRequestUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        req = update_service_request(
            request_id=pk,
            status_value=data["status"],
            resolution_notes=data.get("resolution_notes", ""),
            staff_user=request.user,
        )
        return Response(CustomerServiceRequestSerializer(req).data, status=status.HTTP_200_OK)


class PublicServiceRequestListCreateView(APIView):
    """Public seated customer endpoint to request water, extra food, delay help, or assistance."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request) -> str:
        return "GuestSession"

    def get(self, request):
        qr_token = (request.query_params.get("qr_token") or "").strip() or None
        guest_session = validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=qr_token,
        )
        qs = CustomerServiceRequest.objects.select_related("table", "order", "handled_by").filter(
            table=guest_session.table,
            guest_session_token=guest_session.session_token,
        )
        return Response(CustomerServiceRequestSerializer(qs[:40], many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CustomerServiceRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        qr_token = (data.get("qr_token") or request.query_params.get("qr_token") or "").strip() or None
        guest_session = validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=qr_token,
        )

        customer_name = (request.data.get("customer_name") or "").strip() or "Guest"
        loyalty_token = (request.headers.get("X-Loyalty-Session") or "").strip()
        if loyalty_token:
            customer = validate_loyalty_session_token(loyalty_token, guest_session)
            if customer:
                customer_name = customer.full_name

        req = create_service_request(
            table=guest_session.table,
            request_type=data["request_type"],
            message=data.get("message", ""),
            order_id=data.get("order_id"),
            guest_session_token=guest_session.session_token,
            customer_name=customer_name,
            actor=None,
        )
        return Response(CustomerServiceRequestSerializer(req).data, status=status.HTTP_201_CREATED)


class WaiterPaymentInquiryListCreateView(APIView):
    """GET/POST: Waiter views and records table payment inquiries (never directly marks PAID)."""

    permission_classes = [IsWaiterRole]

    def get(self, request):
        qs = PaymentInquiry.objects.select_related(
            "table", "invoice", "order", "waiter", "admin_reviewed_by"
        ).filter(table__assigned_waiter=request.user)
        return Response(PaymentInquirySerializer(qs[:80], many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = PaymentInquiryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        inquiry = record_payment_inquiry(
            table_id=data["table_id"],
            invoice_id=data.get("invoice_id"),
            order_id=data.get("order_id"),
            customer_response=data["customer_response"],
            notes=data.get("notes", ""),
            notify_admin=data.get("notify_admin", False),
            waiter_user=request.user,
        )
        return Response(PaymentInquirySerializer(inquiry).data, status=status.HTTP_201_CREATED)


class WaiterComplaintListCreateView(APIView):
    """GET/POST: Waiter lists and creates complaints on assigned tables."""

    permission_classes = [IsWaiterRole]

    def get(self, request):
        qs = Complaint.objects.select_related(
            "table", "order", "raised_by", "assigned_admin", "resolved_by"
        ).filter(table__assigned_waiter=request.user)
        return Response(ComplaintSerializer(qs[:100], many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = ComplaintCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        complaint = create_complaint(
            table_id=data["table_id"],
            order_id=data.get("order_id"),
            category=data["category"],
            priority=data["priority"],
            title=data["title"],
            description=data["description"],
            waiter_notes=data.get("waiter_notes", ""),
            escalate_to_admin=data.get("escalate_to_admin", False),
            waiter_user=request.user,
        )
        return Response(ComplaintSerializer(complaint).data, status=status.HTTP_201_CREATED)


class WaiterComplaintDetailView(APIView):
    """PATCH: Waiter adds notes, resolves minor issues, or escalates major complaints to Admin."""

    permission_classes = [IsWaiterRole]

    def patch(self, request, pk: int):
        serializer = ComplaintWaiterUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        complaint = update_complaint_by_waiter(
            complaint_id=pk,
            waiter_user=request.user,
            status_value=data.get("status"),
            waiter_notes=data.get("waiter_notes"),
        )
        return Response(ComplaintSerializer(complaint).data, status=status.HTTP_200_OK)


class WaiterStartCleaningView(APIView):
    """POST: Verify readiness gates and transition assigned table to CLEANING."""

    permission_classes = [IsWaiterRole]

    def post(self, request, table_id: int):
        serializer = TableCleaningActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        table, log = start_table_cleaning(
            table_id=table_id,
            waiter_user=request.user,
            notes=serializer.validated_data.get("notes", ""),
        )
        return Response(
            {
                "detail": f"Table {table.table_number} cleaning started.",
                "table": RestaurantTableSerializer(table).data,
                "cleaning_log": TableCleaningLogSerializer(log).data,
            },
            status=status.HTTP_200_OK,
        )


class WaiterCompleteCleaningView(APIView):
    """POST: Complete table cleaning, confirm all gates clear, and release table to AVAILABLE."""

    permission_classes = [IsWaiterRole]

    def post(self, request, table_id: int):
        serializer = TableCleaningActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        table, log = complete_table_cleaning(
            table_id=table_id,
            waiter_user=request.user,
            notes=serializer.validated_data.get("notes", ""),
        )
        return Response(
            {
                "detail": f"Table {table.table_number} cleaning completed and is now AVAILABLE.",
                "table": RestaurantTableSerializer(table).data,
                "cleaning_log": TableCleaningLogSerializer(log).data,
            },
            status=status.HTTP_200_OK,
        )


class AdminServiceOverviewView(APIView):
    """GET: Consolidated Admin monitoring view for Waiter assignments, serving audits, inquiries, complaints, cleaning & logs."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        tables = (
            RestaurantTable.objects.select_related("assigned_waiter", "last_cleaned_by")
            .filter(is_active=True)
            .order_by("table_number")
        )
        served_orders = (
            Order.objects.select_related(
                "table",
                "table__assigned_waiter",
                "applied_discount",
                "accepted_by",
                "served_by",
                "invoice",
            )
            .prefetch_related("items", "order_time_payments")
            .filter(status=Order.Status.SERVED)
            .order_by("-served_at", "-created_at")[:60]
        )
        service_requests = CustomerServiceRequest.objects.select_related(
            "table", "order", "handled_by"
        ).order_by("-created_at")[:80]
        payment_inquiries = PaymentInquiry.objects.select_related(
            "table", "invoice", "order", "waiter", "admin_reviewed_by"
        ).order_by("-created_at")[:80]
        complaints = Complaint.objects.select_related(
            "table", "order", "raised_by", "assigned_admin", "resolved_by"
        ).order_by("-created_at")[:80]
        cleaning_logs = TableCleaningLog.objects.select_related(
            "table", "waiter"
        ).order_by("-started_at")[:60]
        audit_logs = StaffAuditLog.objects.select_related(
            "actor", "table", "order"
        ).order_by("-created_at")[:100]

        return Response(
            {
                "tables": RestaurantTableSerializer(tables, many=True, context={"request": request}).data,
                "served_orders": AdminOrderSerializer(served_orders, many=True).data,
                "service_requests": CustomerServiceRequestSerializer(service_requests, many=True).data,
                "payment_inquiries": PaymentInquirySerializer(payment_inquiries, many=True).data,
                "complaints": ComplaintSerializer(complaints, many=True).data,
                "cleaning_logs": TableCleaningLogSerializer(cleaning_logs, many=True).data,
                "audit_logs": StaffAuditLogSerializer(audit_logs, many=True).data,
                "summary": {
                    "total_tables": tables.count(),
                    "escalated_complaints": Complaint.objects.filter(status=Complaint.Status.ESCALATED).count(),
                    "open_complaints": Complaint.objects.exclude(status=Complaint.Status.RESOLVED).count(),
                    "pending_payment_inquiries": PaymentInquiry.objects.filter(
                        notified_admin=True, admin_reviewed_at__isnull=True
                    ).count(),
                    "waiting_cleaning": tables.filter(status=RestaurantTable.Status.WAITING_CLEANING).count(),
                    "cleaning_in_progress": tables.filter(status=RestaurantTable.Status.CLEANING).count(),
                },
            },
            status=status.HTTP_200_OK,
        )


class AdminComplaintListView(APIView):
    """GET: Admin lists all Waiter/Customer complaints with optional status/priority filtering."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        qs = Complaint.objects.select_related(
            "table", "order", "raised_by", "assigned_admin", "resolved_by"
        ).all()
        status_filter = (request.query_params.get("status") or "").strip().upper()
        if status_filter:
            qs = qs.filter(status=status_filter)
        priority_filter = (request.query_params.get("priority") or "").strip().upper()
        if priority_filter:
            qs = qs.filter(priority=priority_filter)
        return Response(ComplaintSerializer(qs[:120], many=True).data, status=status.HTTP_200_OK)


class AdminComplaintUpdateView(APIView):
    """PATCH: Admin sets priority, instructions, approvals (refund/replacement), and resolves complaints."""

    permission_classes = [IsAdminRole]

    def patch(self, request, pk: int):
        serializer = ComplaintAdminUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        complaint = update_complaint_by_admin(
            complaint_id=pk,
            admin_user=request.user,
            priority=data.get("priority"),
            status_value=data.get("status"),
            admin_instructions=data.get("admin_instructions"),
            resolution_action=data.get("resolution_action"),
        )
        return Response(ComplaintSerializer(complaint).data, status=status.HTTP_200_OK)


class AdminPaymentInquiryAcknowledgeView(APIView):
    """PATCH: Admin marks a Waiter payment inquiry as reviewed."""

    permission_classes = [IsAdminRole]

    def patch(self, request, pk: int):
        inquiry = get_object_or_404(PaymentInquiry.objects.select_related("table", "order"), pk=pk)
        inquiry.admin_reviewed_by = request.user
        inquiry.admin_reviewed_at = timezone.now()
        inquiry.save(update_fields=["admin_reviewed_by", "admin_reviewed_at"])
        StaffAuditLog.objects.create(
            actor=request.user,
            actor_role=request.user.role,
            action="PAYMENT_INQUIRY_REVIEWED",
            table=inquiry.table,
            order=inquiry.order,
            details=f"Admin @{request.user.username} reviewed payment inquiry #{inquiry.id} for Table {inquiry.table.table_number}",
        )
        return Response(PaymentInquirySerializer(inquiry).data, status=status.HTTP_200_OK)
