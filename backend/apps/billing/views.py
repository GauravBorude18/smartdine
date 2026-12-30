"""Admin billing/GST/cash/reminder APIs and Customer invoice/payment endpoints."""

from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole
from apps.loyalty.otp_service import validate_loyalty_session_token
from apps.tables.models import GuestSession
from apps.tables.services import validate_guest_session_token

from .models import Invoice, Payment, RestaurantSetting
from .pdf_generator import build_a4_invoice_pdf, build_thermal_receipt_pdf
from .reminder_service import evaluate_and_create_due_reminders, get_active_unpaid_alerts
from .serializers import (
    AdminInvoiceSerializer,
    AdminRecordPaymentSerializer,
    AdminRefundSerializer,
    CustomerInvoiceSerializer,
    InvoiceCreateInputSerializer,
    RazorpayCreateOrderSerializer,
    RazorpayVerifySerializer,
    RestaurantSettingSerializer,
)
from .services import (
    create_or_consolidate_invoice,
    create_razorpay_gateway_order,
    process_razorpay_webhook,
    record_admin_payment,
    record_admin_refund,
    verify_razorpay_payment_signature,
)


class _PublicGuestLoyaltyMixin:
    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request) -> str:
        return "GuestSession"

    def _authenticate(self, request, *, allow_guest_only: bool = False):
        qr_token = (request.query_params.get("qr_token") or "").strip() or None
        guest_session = validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=qr_token,
        )
        loyalty_token = (request.headers.get("X-Loyalty-Session") or "").strip()
        if loyalty_token:
            customer = validate_loyalty_session_token(loyalty_token, guest_session)
            return guest_session, customer

        if allow_guest_only:
            from apps.orders.models import Order

            has_guest_orders = Order.objects.filter(
                guest_session_token=guest_session.session_token,
                table=guest_session.table,
                customer__isnull=True,
            ).exists()
            has_registered_orders = Order.objects.filter(
                guest_session_token=guest_session.session_token,
                table=guest_session.table,
                customer__isnull=False,
            ).exists()
            if has_guest_orders and not has_registered_orders:
                return guest_session, None

        customer = validate_loyalty_session_token(None, guest_session)
        return guest_session, customer


class AdminRestaurantSettingView(APIView):
    """Read or update configurable restaurant metadata and default GST rates."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        setting = RestaurantSetting.get_active()
        return Response(RestaurantSettingSerializer(setting).data, status=status.HTTP_200_OK)

    def put(self, request):
        setting = RestaurantSetting.get_active()
        serializer = RestaurantSettingSerializer(setting, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class AdminInvoiceListCreateView(APIView):
    """Admin-only list of all bills/invoices or manual single/consolidated invoice creation."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        # Evaluate reminders automatically so Admin dashboard reflects up-to-date alert stages.
        evaluate_and_create_due_reminders()
        qs = Invoice.objects.select_related("table", "customer").prefetch_related(
            "orders", "payments", "audit_logs", "reminders"
        )
        pstatus = (request.query_params.get("payment_status") or "").strip().upper()
        if pstatus == "OUTSTANDING":
            qs = qs.filter(outstanding_amount__gt=0)
        elif pstatus and pstatus != "ALL":
            qs = qs.filter(payment_status=pstatus)

        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(invoice_number__icontains=search)
                | Q(table_number_snapshot__icontains=search)
                | Q(customer_name_snapshot__icontains=search)
                | Q(customer_mobile_snapshot__icontains=search)
            )
        return Response(AdminInvoiceSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = InvoiceCreateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = create_or_consolidate_invoice(
            table_id=serializer.validated_data.get("table_id"),
            order_ids=serializer.validated_data.get("order_ids"),
            generated_by=request.user,
        )
        return Response(AdminInvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED)


class AdminInvoiceDetailView(APIView):
    """Admin retrieve full invoice details, payments, and audit logs."""

    permission_classes = [IsAdminRole]

    def get(self, request, pk):
        invoice = get_object_or_404(
            Invoice.objects.prefetch_related("orders", "payments", "audit_logs", "reminders"),
            pk=pk,
        )
        return Response(AdminInvoiceSerializer(invoice).data, status=status.HTTP_200_OK)


class AdminInvoicePDFView(APIView):
    """Stream ReportLab A4 PDF (?format=a4) or 80mm Thermal PDF (?format=thermal)."""

    permission_classes = [IsAdminRole]

    def perform_content_negotiation(self, request, force=False):
        # Allow ?format=a4 and ?format=thermal without triggering DRF renderer 404 override.
        renderer = self.get_renderers()[0]
        return (renderer, "application/pdf")

    def get(self, request, pk):
        invoice = get_object_or_404(Invoice, pk=pk)
        fmt = (request.query_params.get("pdf_format") or request.query_params.get("format") or "a4").strip().lower()
        if fmt == "thermal":
            pdf_bytes = build_thermal_receipt_pdf(invoice)
            filename = f"{invoice.invoice_number}_thermal_80mm.pdf"
        else:
            pdf_bytes = build_a4_invoice_pdf(invoice)
            filename = f"{invoice.invoice_number}_a4.pdf"

        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{filename}"'
        return resp


class AdminRecordPaymentView(APIView):
    """Admin authorized endpoint to record partial or full Cash/UPI/Card payment."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        serializer = AdminRecordPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = record_admin_payment(
            invoice_id=pk,
            amount=serializer.validated_data["amount"],
            payment_method=serializer.validated_data["payment_method"],
            admin_user=request.user,
            transaction_reference=serializer.validated_data.get("transaction_reference", ""),
            remarks=serializer.validated_data.get("remarks", ""),
        )
        return Response(AdminInvoiceSerializer(invoice).data, status=status.HTTP_200_OK)


class AdminRefundView(APIView):
    """Admin authorized refund recording with full audit trail."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        serializer = AdminRefundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = record_admin_refund(
            invoice_id=pk,
            amount=serializer.validated_data["amount"],
            admin_user=request.user,
            remarks=serializer.validated_data.get("remarks", ""),
        )
        return Response(AdminInvoiceSerializer(invoice).data, status=status.HTTP_200_OK)


class AdminPaymentAlertsView(APIView):
    """Return active unpaid bill alerts & run 30m -> 1h -> hourly reminder evaluation."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        alerts = get_active_unpaid_alerts()
        return Response({"alerts": alerts, "count": len(alerts)}, status=status.HTTP_200_OK)


class PublicCustomerInvoiceListView(_PublicGuestLoyaltyMixin, APIView):
    """List verified customer or guest invoices belonging strictly to the active table/guest session."""

    def get(self, request):
        guest_session, _customer = self._authenticate(request, allow_guest_only=True)
        invoices = (
            Invoice.objects.prefetch_related("payments")
            .filter(
                guest_session_token=guest_session.session_token,
                table=guest_session.table,
            )
            .order_by("-created_at")
        )
        return Response(CustomerInvoiceSerializer(invoices, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        """Allow customer in AFTER_MEAL mode to consolidate SERVED table visit orders into one bill."""
        guest_session, _customer = self._authenticate(request, allow_guest_only=True)
        order_ids = list(
            guest_session.table.orders.filter(
                guest_session_token=guest_session.session_token,
                status="SERVED",
            ).values_list("id", flat=True)
        )
        if not order_ids:
            raise ValidationError({"orders": "Only SERVED orders can be included in a consolidated invoice."})
        invoice = create_or_consolidate_invoice(order_ids=order_ids)
        return Response(CustomerInvoiceSerializer(invoice).data, status=status.HTTP_200_OK)


class PublicCustomerInvoiceDetailView(_PublicGuestLoyaltyMixin, APIView):
    """Retrieve a single customer invoice if owned by requesting guest session & table."""

    def get(self, request, pk):
        guest_session, _customer = self._authenticate(request, allow_guest_only=True)
        invoice = get_object_or_404(Invoice.objects.prefetch_related("payments"), pk=pk)
        if (
            invoice.guest_session_token != guest_session.session_token
            or invoice.table_id != guest_session.table_id
        ):
            return Response(
                {"detail": "You are not authorized to access this invoice."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(CustomerInvoiceSerializer(invoice).data, status=status.HTTP_200_OK)


class PublicRazorpayCreateOrderView(_PublicGuestLoyaltyMixin, APIView):
    """Initiate a server-side Razorpay checkout order (or return placeholder notice if unconfigured)."""

    def post(self, request):
        guest_session, customer = self._authenticate(request, allow_guest_only=True)
        serializer = RazorpayCreateOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = create_razorpay_gateway_order(
            customer=customer,
            guest_session_token=guest_session.session_token,
            invoice_id=serializer.validated_data.get("invoice_id"),
            order_id=serializer.validated_data.get("order_id"),
            amount=serializer.validated_data.get("amount"),
        )
        return Response(result, status=status.HTTP_200_OK)


class PublicRazorpayVerifyPaymentView(_PublicGuestLoyaltyMixin, APIView):
    """Verify Razorpay payment signature server-side before marking PAID."""

    def post(self, request):
        serializer = RazorpayVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        qr_token = (request.query_params.get("qr_token") or "").strip() or None
        raw_guest = (request.headers.get("X-Guest-Session") or "").strip()

        try:
            guest_session, _customer = self._authenticate(request)
        except (AuthenticationFailed, NotAuthenticated):
            # Allow idempotent duplicate callback / post-webhook verify only for an already-PAID
            # payment owned by the recently completed GuestSession.
            completed_gs = (
                GuestSession.objects.select_related("table")
                .filter(
                    session_token=raw_guest,
                    is_active=False,
                    expires_at__gt=timezone.now(),
                )
                .first()
            )
            if not completed_gs or (qr_token and completed_gs.table.qr_token != qr_token):
                raise
            already_paid = Payment.objects.filter(
                gateway_order_id=serializer.validated_data["razorpay_order_id"],
                gateway_payment_id=serializer.validated_data["razorpay_payment_id"],
                status=Payment.Status.PAID,
            ).first()
            if not already_paid:
                raise
            guest_session = completed_gs

        payment = verify_razorpay_payment_signature(
            gateway_order_id=serializer.validated_data["razorpay_order_id"],
            gateway_payment_id=serializer.validated_data["razorpay_payment_id"],
            gateway_signature=serializer.validated_data["razorpay_signature"],
            guest_session_token=guest_session.session_token,
        )
        payload = {"detail": "Payment verified successfully.", "payment_id": payment.id}
        if payment.invoice:
            payload["invoice"] = CustomerInvoiceSerializer(payment.invoice).data
        return Response(payload, status=status.HTTP_200_OK)


@method_decorator(csrf_exempt, name="dispatch")
class RazorpayWebhookView(APIView):
    """Signature-verified & idempotent webhook processor for Razorpay events."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        signature = request.headers.get("X-Razorpay-Signature", "")
        event_id = request.headers.get("X-Razorpay-Event-Id", "")
        result = process_razorpay_webhook(
            raw_body=request.body,
            signature=signature,
            event_id=event_id,
        )
        return Response(result, status=status.HTTP_200_OK)
