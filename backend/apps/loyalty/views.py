"""Public customer OTP/loyalty views and Admin discount management views."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole
from apps.tables.services import validate_guest_session_token

from .analytics_export import (
    build_coupon_analytics_excel,
    build_coupon_analytics_pdf,
)
from .analytics_service import get_coupon_analytics_report

from .discount_service import (
    evaluate_discounts_for_subtotal,
    get_completed_orders_count,
    list_customer_discounts_for_profile,
)
from .models import CustomerDiscountUsage, Discount, RewardConfiguration
from .otp_service import (
    send_customer_otp,
    update_customer_profile_name,
    validate_loyalty_session_token,
    verify_customer_otp,
)
from .rewards_service import (
    evaluate_points_redemption,
    get_admin_reward_analytics,
    get_customer_reward_summary,
)
from .serializers import (
    AdminDiscountSerializer,
    AdminDiscountUsageSerializer,
    CustomerProfileUpdateSerializer,
    OrderDiscountPreviewSerializer,
    RewardConfigurationSerializer,
    SendOTPSerializer,
    VerifyOTPSerializer,
)
from .validators import mask_mobile_number


def _resolve_guest_session(request, expected_qr_token: str | None = None):
    guest_token = request.headers.get("X-Guest-Session")
    cleaned_qr = (expected_qr_token or "").strip() or None
    return validate_guest_session_token(guest_token, expected_qr_token=cleaned_qr)


class _PublicGuestMixin:
    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request) -> str:
        return "GuestSession"


class PublicLoyaltySendOTPView(_PublicGuestMixin, APIView):
    """Issue a 6-digit OTP bound to an active guest session."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_send"

    def post(self, request):
        serializer = SendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        guest_session = _resolve_guest_session(
            request,
            serializer.validated_data.get("qr_token"),
        )
        payload = send_customer_otp(
            mobile_number=serializer.validated_data["mobile_number"],
            guest_session=guest_session,
        )
        return Response(payload, status=status.HTTP_200_OK)


class PublicLoyaltyVerifyOTPView(_PublicGuestMixin, APIView):
    """Verify OTP and return signed loyalty_session_token + customer profile + eligible discounts."""

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        guest_session = _resolve_guest_session(
            request,
            serializer.validated_data.get("qr_token"),
        )
        result = verify_customer_otp(
            mobile_number=serializer.validated_data["mobile_number"],
            otp=serializer.validated_data["otp"],
            guest_session=guest_session,
            full_name=serializer.validated_data.get("full_name"),
        )
        return Response(result, status=status.HTTP_200_OK)


class PublicLoyaltyProfileView(_PublicGuestMixin, APIView):
    """Read or update the verified customer's profile, order history, and eligible discounts."""

    def _authenticate_customer(self, request):
        guest_session = _resolve_guest_session(request, request.query_params.get("qr_token"))
        loyalty_token = request.headers.get("X-Loyalty-Session")
        customer = validate_loyalty_session_token(loyalty_token, guest_session)
        return guest_session, customer

    def _build_profile_payload(self, customer) -> dict:
        recent_orders = [
            {
                "id": o.id,
                "order_number": o.order_number,
                "table_number": o.table.table_number,
                "status": o.status,
                "subtotal": str(o.subtotal),
                "discount_amount": str(o.discount_amount),
                "net_amount": str(o.net_amount),
                "applied_discount_name": o.applied_discount.name if o.applied_discount else None,
                "created_at": o.created_at,
            }
            for o in customer.orders.select_related("table", "applied_discount").order_by("-created_at")[:15]
        ]
        return {
            "id": customer.id,
            "full_name": customer.full_name,
            "masked_mobile": mask_mobile_number(customer.mobile_number),
            "is_phone_verified": customer.is_phone_verified,
            "orders_count": customer.orders.count(),
            "completed_orders_count": get_completed_orders_count(customer),
            "eligible_discounts": list_customer_discounts_for_profile(customer),
            "reward_summary": get_customer_reward_summary(customer),
            "order_history": recent_orders,
        }

    def get(self, request):
        _guest_session, customer = self._authenticate_customer(request)
        return Response(self._build_profile_payload(customer), status=status.HTTP_200_OK)

    def patch(self, request):
        guest_session, customer = self._authenticate_customer(request)
        serializer = CustomerProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_customer_profile_name(
            customer=customer,
            guest_session=guest_session,
            raw_full_name=serializer.validated_data["full_name"],
        )
        return Response(self._build_profile_payload(updated), status=status.HTTP_200_OK)


class PublicOrderDiscountPreviewView(_PublicGuestMixin, APIView):
    """Server-side cart discount evaluation returning single best or requested eligible discount."""

    def post(self, request):
        from apps.orders.services import _build_validated_order_items

        serializer = OrderDiscountPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        guest_session = _resolve_guest_session(request, data.get("qr_token"))
        customer = validate_loyalty_session_token(
            request.headers.get("X-Loyalty-Session"),
            guest_session,
        )

        _items, subtotal = _build_validated_order_items(data["items"])
        preview = evaluate_discounts_for_subtotal(
            customer=customer,
            subtotal=subtotal,
            discount_id=data.get("discount_id"),
            promo_code=data.get("promo_code"),
            discount_ids=data.get("discount_ids"),
            skip_discount=data.get("skip_discount", False),
            lock_selected=False,
        )
        from decimal import Decimal

        avail_after_coupon = max(Decimal("0.00"), subtotal - preview["applied_savings_decimal"])
        points_redeemed, points_discount = evaluate_points_redemption(
            customer=customer,
            available_after_coupon=avail_after_coupon,
            redeem_points=data.get("redeem_points", 0),
            has_applied_discount=bool(preview["applied_discount_obj"] and preview["applied_savings_decimal"] > Decimal("0.00")),
        )
        final_net = max(
            Decimal("0.00"),
            avail_after_coupon - points_discount,
        ).quantize(Decimal("0.01"))
        return Response(
            {
                "completed_orders_count": preview["completed_orders_count"],
                "subtotal": preview["subtotal"],
                "discount_amount": preview["discount_amount"],
                "points_redeemed": points_redeemed,
                "points_discount_amount": str(points_discount),
                "net_amount": str(final_net),
                "applied_discount": preview["applied_discount"],
                "eligible_discounts": preview["eligible_discounts"],
                "reward_summary": get_customer_reward_summary(customer),
            },
            status=status.HTTP_200_OK,
        )


class AdminDiscountListCreateView(generics.ListCreateAPIView):
    """Admin-only CRUD list/create endpoint for loyalty & promotional discount rules."""

    permission_classes = [IsAdminRole]
    serializer_class = AdminDiscountSerializer
    pagination_class = None

    def get_queryset(self):
        qs = Discount.objects.select_related("created_by").prefetch_related("usages").all()
        rule_type = (self.request.query_params.get("rule_type") or "").strip().upper()
        if rule_type:
            qs = qs.filter(rule_type=rule_type)
        is_active = self.request.query_params.get("is_active")
        if is_active in ("true", "false"):
            qs = qs.filter(is_active=(is_active == "true"))
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class AdminDiscountDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Admin-only retrieve, update, or deactivate/delete discount endpoint."""

    permission_classes = [IsAdminRole]
    serializer_class = AdminDiscountSerializer
    queryset = Discount.objects.select_related("created_by").prefetch_related("usages").all()

    def perform_destroy(self, instance):
        # Soft-deactivate instead of deleting if usage history exists so audit records stay intact.
        if instance.usages.exists() or instance.orders.exists():
            instance.is_active = False
            instance.save(update_fields=["is_active", "updated_at"])
        else:
            instance.delete()


class AdminDiscountToggleView(APIView):
    """Admin-only immediate active/inactive toggle for a discount rule."""

    permission_classes = [IsAdminRole]

    def patch(self, request, pk):
        discount = get_object_or_404(Discount, pk=pk)
        next_active = request.data.get("is_active")
        if isinstance(next_active, bool):
            discount.is_active = next_active
        else:
            discount.is_active = not discount.is_active
        discount.save(update_fields=["is_active", "updated_at"])
        return Response(AdminDiscountSerializer(discount).data, status=status.HTTP_200_OK)


class AdminDiscountUsageListView(APIView):
    """Admin-only usage ledger view across all discounts or for a specific discount."""

    permission_classes = [IsAdminRole]

    def get(self, request, pk=None):
        usages = CustomerDiscountUsage.objects.select_related(
            "customer",
            "discount",
            "order",
            "order__table",
        ).all()
        if pk is not None:
            get_object_or_404(Discount, pk=pk)
            usages = usages.filter(discount_id=pk)

        status_filter = (request.query_params.get("status") or "").strip().upper()
        if status_filter in (
            CustomerDiscountUsage.Status.APPLIED,
            CustomerDiscountUsage.Status.REDEEMED,
            CustomerDiscountUsage.Status.RELEASED,
        ):
            usages = usages.filter(status=status_filter)

        return Response(AdminDiscountUsageSerializer(usages, many=True).data, status=status.HTTP_200_OK)


def _parse_analytics_filters(request) -> tuple[str, int | None]:
    period = request.query_params.get("period") or "all"
    raw_discount_id = (request.query_params.get("discount_id") or "").strip()
    discount_id = None
    if raw_discount_id:
        try:
            discount_id = int(raw_discount_id)
        except ValueError as exc:
            raise ValidationError({"discount_id": "Discount ID must be a valid integer."}) from exc
    return period, discount_id


class AdminCouponAnalyticsView(APIView):
    """Admin-only MySQL-backed coupon analytics summary, breakdown, and paid usage history."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        period, discount_id = _parse_analytics_filters(request)
        report = get_coupon_analytics_report(period=period, discount_id=discount_id)
        return Response(report, status=status.HTTP_200_OK)


class AdminCouponAnalyticsExportView(APIView):
    """Admin-only PDF and Excel (.xlsx) export for coupon analytics reports."""

    permission_classes = [IsAdminRole]

    def perform_content_negotiation(self, request, force=False):
        # Allow ?format=pdf and ?format=excel without triggering DRF renderer 404 override.
        renderer = self.get_renderers()[0]
        return (renderer, "application/octet-stream")

    def get(self, request):
        period, discount_id = _parse_analytics_filters(request)
        fmt = (
            request.query_params.get("export_format")
            or request.query_params.get("format")
            or "pdf"
        ).strip().lower()
        if fmt not in ("pdf", "excel", "xlsx"):
            raise ValidationError({"format": "Supported export formats are 'pdf' and 'excel'."})

        report = get_coupon_analytics_report(period=period, discount_id=discount_id)
        period_slug = report["period"]

        if fmt == "pdf":
            payload = build_coupon_analytics_pdf(report)
            response = HttpResponse(payload, content_type="application/pdf")
            response["Content-Disposition"] = (
                f'attachment; filename="smartdine_coupon_analytics_{period_slug}.pdf"'
            )
            return response

        payload = build_coupon_analytics_excel(report)
        response = HttpResponse(
            payload,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            f'attachment; filename="smartdine_coupon_analytics_{period_slug}.xlsx"'
        )
        return response


class PublicCustomerRewardsView(_PublicGuestMixin, APIView):
    """Customer-facing verified reward points summary (available, earned, redeemed, expired, history)."""

    def get(self, request):
        guest_session = _resolve_guest_session(request, request.query_params.get("qr_token"))
        customer = validate_loyalty_session_token(
            request.headers.get("X-Loyalty-Session"),
            guest_session,
        )
        return Response(get_customer_reward_summary(customer), status=status.HTTP_200_OK)


class AdminRewardConfigView(APIView):
    """Admin-only view and update of global loyalty reward points configuration."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        config = RewardConfiguration.get_active()
        return Response(RewardConfigurationSerializer(config).data, status=status.HTTP_200_OK)

    def put(self, request):
        config = RewardConfiguration.get_active()
        serializer = RewardConfigurationSerializer(config, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(updated_by=request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        config = RewardConfiguration.get_active()
        serializer = RewardConfigurationSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(updated_by=request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AdminRewardAnalyticsView(APIView):
    """Admin-only reward points analytics and masked customer reward ledger history."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        period = request.query_params.get("period") or "all"
        return Response(get_admin_reward_analytics(period=period), status=status.HTTP_200_OK)


class PublicConversionOfferView(_PublicGuestMixin, APIView):
    """Return Admin-configured guest-to-registered promotional message and approved active offer (if any)."""

    def get(self, request):
        from django.utils import timezone

        _resolve_guest_session(request, request.query_params.get("qr_token"))
        config = RewardConfiguration.get_active()
        now = timezone.now()

        approved_offer = None
        featured = config.featured_conversion_discount
        if featured and featured.is_active and featured.valid_from <= now <= featured.valid_until:
            approved_offer = featured
        elif not config.featured_conversion_discount_id:
            approved_offer = (
                Discount.objects.filter(
                    is_active=True,
                    valid_from__lte=now,
                    valid_until__gte=now,
                    rule_type__in=[
                        Discount.RuleType.FIRST_ORDER,
                        Discount.RuleType.SECOND_ORDER,
                    ],
                )
                .order_by("id")
                .first()
            )

        offer_payload = None
        if approved_offer:
            offer_payload = {
                "id": approved_offer.id,
                "name": approved_offer.name,
                "description": approved_offer.description,
                "rule_type": approved_offer.rule_type,
                "discount_type": approved_offer.discount_type,
                "discount_value": str(approved_offer.discount_value),
                "min_order_amount": str(approved_offer.min_order_amount),
                "max_discount_amount": str(approved_offer.max_discount_amount)
                if approved_offer.max_discount_amount is not None
                else None,
                "valid_from": approved_offer.valid_from,
                "valid_until": approved_offer.valid_until,
                "min_completed_orders": approved_offer.min_completed_orders,
                "max_completed_orders": approved_offer.max_completed_orders,
            }

        return Response(
            {
                "promotional_title": config.guest_conversion_title,
                "promotional_message": config.guest_conversion_message,
                "has_active_offer": approved_offer is not None,
                "offer": offer_payload,
            },
            status=status.HTTP_200_OK,
        )
