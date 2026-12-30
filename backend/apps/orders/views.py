"""Public customer table session, menu browsing, order endpoints, and kitchen queue read endpoint."""

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole, IsKitchenRole
from apps.loyalty.otp_service import validate_loyalty_session_token
from apps.menu.models import Category, MenuItem
from apps.tables.models import RestaurantTable
from apps.tables.services import (
    create_or_validate_guest_session,
    validate_guest_session_token,
)

from .models import Order, OrderItemResolution
from .serializers import (
    AdminOrderSerializer,
    AdminResolutionAcknowledgeSerializer,
    CustomerItemReplaceSerializer,
    CustomerOrderSerializer,
    KitchenItemStatusSerializer,
    KitchenItemUnavailableSerializer,
    KitchenOrderSerializer,
    KitchenOrderStatusSerializer,
    OrderCreateSerializer,
    OrderItemResolutionSerializer,
    OrderUpdateSerializer,
    PublicCategorySerializer,
    PublicMenuItemSerializer,
)
from .services import (
    acknowledge_admin_item_resolution,
    cancel_pending_customer_order,
    cancel_unavailable_order_item,
    create_customer_order,
    mark_kitchen_order_item_unavailable,
    replace_unavailable_order_item,
    transition_kitchen_order_item_status,
    transition_kitchen_order_status,
    update_pending_customer_order,
)


class _PublicGuestAuthMixin:
    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request) -> str:
        return "GuestSession"


class PublicTableResolveView(_PublicGuestAuthMixin, APIView):
    """Validate a scanned table QR token and issue/confirm a guest session token."""

    def get(self, request, qr_token):
        table = get_object_or_404(
            RestaurantTable,
            qr_token=qr_token,
            is_active=True,
        )
        if table.status == RestaurantTable.Status.INACTIVE:
            return Response(
                {"detail": "This table is currently inactive."},
                status=status.HTTP_404_NOT_FOUND,
            )

        existing_token = (request.headers.get("X-Guest-Session") or "").strip() or None
        session = create_or_validate_guest_session(table, existing_token=existing_token)
        return Response(
            {
                "table": {
                    "id": table.id,
                    "table_number": table.table_number,
                    "capacity": table.capacity,
                    "status": table.status,
                },
                "guest_session_token": session.session_token,
                "expires_at": session.expires_at,
            },
            status=status.HTTP_200_OK,
        )


class PublicMenuListView(APIView):
    """Return active categories and active, available food items for customers."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        categories = Category.objects.filter(is_active=True).order_by("display_order", "name")
        items = MenuItem.objects.select_related("category").filter(
            category__is_active=True,
            is_active=True,
            is_available=True,
        )

        category_id = request.query_params.get("category")
        search = request.query_params.get("search")
        food_type = request.query_params.get("food_type")
        is_veg = request.query_params.get("is_veg")

        if category_id:
            items = items.filter(category_id=category_id)
        if search:
            items = items.filter(Q(name__icontains=search) | Q(description__icontains=search))
        if food_type in (MenuItem.FoodType.VEG, MenuItem.FoodType.NON_VEG):
            items = items.filter(food_type=food_type)
        elif is_veg in ("true", "false"):
            items = items.filter(
                food_type=MenuItem.FoodType.VEG if is_veg == "true" else MenuItem.FoodType.NON_VEG
            )

        return Response(
            {
                "categories": PublicCategorySerializer(
                    categories, many=True, context={"request": request}
                ).data,
                "items": PublicMenuItemSerializer(
                    items, many=True, context={"request": request}
                ).data,
            },
            status=status.HTTP_200_OK,
        )


class PublicOrderListCreateView(_PublicGuestAuthMixin, APIView):
    """List orders for the active guest session or submit a new verified customer order."""

    def get(self, request):
        qr_token = (request.query_params.get("qr_token") or "").strip() or None
        guest_session = validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=qr_token,
        )
        orders = (
            Order.objects.select_related("table", "customer", "applied_discount", "invoice")
            .prefetch_related(
                "items__reported_unavailable_by",
                "order_time_payments",
                "item_resolutions__reported_by",
                "item_resolutions__resolved_by_admin",
            )
            .filter(
                guest_session_token=guest_session.session_token,
                table=guest_session.table,
            )
        )
        return Response(CustomerOrderSerializer(orders, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        guest_session = validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=data["qr_token"],
        )
        loyalty_token = (request.headers.get("X-Loyalty-Session") or "").strip()
        if loyalty_token:
            customer = validate_loyalty_session_token(loyalty_token, guest_session)
        elif data.get("continue_as_guest"):
            customer = None
        else:
            customer = validate_loyalty_session_token(None, guest_session)

        order = create_customer_order(
            table=guest_session.table,
            guest_session_token=guest_session.session_token,
            customer=customer,
            customer_name=data.get("customer_name", ""),
            items_data=data["items"],
            notes=data.get("notes", ""),
            client_request_id=data.get("client_request_id"),
            discount_id=data.get("discount_id"),
            promo_code=data.get("promo_code"),
            discount_ids=data.get("discount_ids"),
            skip_discount=data.get("skip_discount", False),
            redeem_points=data.get("redeem_points", 0),
            payment_mode=data.get("payment_mode", Order.PaymentMode.AFTER_MEAL),
        )
        return Response(CustomerOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class PublicOrderDetailView(_PublicGuestAuthMixin, APIView):
    """Retrieve, edit, or cancel a customer order owned by the active guest session."""

    def _resolve_session(self, request):
        qr_token = (request.query_params.get("qr_token") or "").strip() or None
        return validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=qr_token,
        )

    def get(self, request, pk):
        guest_session = self._resolve_session(request)
        order = (
            Order.objects.select_related("table", "customer")
            .prefetch_related("items")
            .filter(pk=pk)
            .first()
        )
        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        if (
            order.guest_session_token != guest_session.session_token
            or order.table_id != guest_session.table_id
        ):
            return Response(
                {"detail": "You are not authorized to view this order."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(CustomerOrderSerializer(order).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        guest_session = self._resolve_session(request)
        serializer = OrderUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        order = update_pending_customer_order(
            order_id=pk,
            guest_session_token=guest_session.session_token,
            table_id=guest_session.table_id,
            items_data=data.get("items"),
            notes=data.get("notes"),
        )
        return Response(CustomerOrderSerializer(order).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        guest_session = self._resolve_session(request)
        order = cancel_pending_customer_order(
            order_id=pk,
            guest_session_token=guest_session.session_token,
            table_id=guest_session.table_id,
        )
        return Response(
            {"detail": "Order cancelled successfully", "order": CustomerOrderSerializer(order).data},
            status=status.HTTP_200_OK,
        )


class KitchenOrderListView(APIView):
    """Kitchen-only display queue (REST polling)."""

    permission_classes = [IsKitchenRole]

    def get(self, request):
        status_param = (request.query_params.get("status") or "").strip().upper()
        queryset = Order.objects.select_related(
            "table",
            "table__assigned_waiter",
            "applied_discount",
            "accepted_by",
            "served_by",
            "rejected_by",
        ).prefetch_related(
            "items__reported_unavailable_by",
            "item_resolutions__reported_by",
            "item_resolutions__resolved_by_admin",
        )
        if status_param == "ALL":
            orders = queryset.order_by("created_at")
        else:
            if status_param:
                statuses = [s.strip() for s in status_param.split(",") if s.strip()]
            else:
                statuses = [
                    Order.Status.PENDING,
                    Order.Status.ACCEPTED,
                    Order.Status.PREPARING,
                    Order.Status.READY,
                ]
            orders = queryset.filter(status__in=statuses).order_by("created_at")
        return Response(KitchenOrderSerializer(orders, many=True).data, status=status.HTTP_200_OK)


class KitchenOrderStatusUpdateView(APIView):
    """Allow KITCHEN staff to accept, reject (with reason), and advance order statuses."""

    permission_classes = [IsKitchenRole]

    def patch(self, request, pk):
        serializer = KitchenOrderStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = transition_kitchen_order_status(
            order_id=pk,
            target_status=serializer.validated_data["status"],
            staff_user=request.user,
            rejection_reason=serializer.validated_data.get("rejection_reason", ""),
        )
        return Response(KitchenOrderSerializer(order).data, status=status.HTTP_200_OK)


class AdminOrderListView(APIView):
    """Admin-only monitoring endpoint across all orders with customer details and audit info."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        orders = (
            Order.objects.select_related(
                "table",
                "table__assigned_waiter",
                "customer",
                "applied_discount",
                "accepted_by",
                "served_by",
                "rejected_by",
                "invoice",
            )
            .prefetch_related(
                "items__reported_unavailable_by",
                "item_resolutions__reported_by",
                "item_resolutions__resolved_by_admin",
            )
            .all()
            .order_by("-created_at")
        )
        status_param = (request.query_params.get("status") or "").strip().upper()
        if status_param and status_param != "ALL":
            statuses = [s.strip() for s in status_param.split(",") if s.strip()]
            orders = orders.filter(status__in=statuses)

        table_id = (request.query_params.get("table") or "").strip()
        if table_id:
            orders = orders.filter(table_id=table_id)

        search = (request.query_params.get("search") or "").strip()
        if search:
            orders = orders.filter(
                Q(order_number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer__mobile_number__icontains=search)
                | Q(table__table_number__icontains=search)
            )

        return Response(AdminOrderSerializer(orders, many=True).data, status=status.HTTP_200_OK)


class PublicOrderItemCancelView(_PublicGuestAuthMixin, APIView):
    """Customer Option A: Cancel an unavailable item and recalculate order/billing totals."""

    def post(self, request, order_id, item_id):
        qr_token = (request.query_params.get("qr_token") or "").strip() or None
        guest_session = validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=qr_token,
        )
        order, resolution = cancel_unavailable_order_item(
            order_id=order_id,
            item_id=item_id,
            guest_session_token=guest_session.session_token,
            table_id=guest_session.table_id,
        )
        return Response(
            {
                "detail": f"{resolution.original_item_name} cancelled and removed from your active bill.",
                "order": CustomerOrderSerializer(order).data,
                "resolution": OrderItemResolutionSerializer(resolution).data,
            },
            status=status.HTTP_200_OK,
        )


class PublicOrderItemReplaceView(_PublicGuestAuthMixin, APIView):
    """Customer Option B: Replace an unavailable item with an available menu item."""

    def post(self, request, order_id, item_id):
        qr_token = (request.query_params.get("qr_token") or "").strip() or None
        guest_session = validate_guest_session_token(
            request.headers.get("X-Guest-Session"),
            expected_qr_token=qr_token,
        )
        serializer = CustomerItemReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order, resolution = replace_unavailable_order_item(
            order_id=order_id,
            item_id=item_id,
            replacement_menu_item_id=serializer.validated_data["replacement_menu_item_id"],
            guest_session_token=guest_session.session_token,
            table_id=guest_session.table_id,
        )
        return Response(
            {
                "detail": (
                    f"{resolution.original_item_name} replaced with {resolution.replacement_item_name}."
                ),
                "order": CustomerOrderSerializer(order).data,
                "resolution": OrderItemResolutionSerializer(resolution).data,
            },
            status=status.HTTP_200_OK,
        )


class KitchenOrderItemUnavailableView(APIView):
    """Kitchen-only endpoint to flag an active order item as unavailable with a mandatory reason."""

    permission_classes = [IsKitchenRole]

    def post(self, request, item_id):
        serializer = KitchenItemUnavailableSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = mark_kitchen_order_item_unavailable(
            item_id=item_id,
            reason_code=serializer.validated_data["reason_code"],
            remarks=serializer.validated_data.get("remarks", ""),
            staff_user=request.user,
            mark_menu_unavailable=serializer.validated_data.get("mark_menu_unavailable", False),
        )
        return Response(KitchenOrderSerializer(order).data, status=status.HTTP_200_OK)


class KitchenOrderItemStatusView(APIView):
    """Kitchen-only endpoint to step individual replacement/active items (ACTIVE -> PREPARING -> READY)."""

    permission_classes = [IsKitchenRole]

    def patch(self, request, item_id):
        serializer = KitchenItemStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = transition_kitchen_order_item_status(
            item_id=item_id,
            target_status=serializer.validated_data["item_status"],
            staff_user=request.user,
        )
        return Response(KitchenOrderSerializer(order).data, status=status.HTTP_200_OK)


class AdminItemResolutionListView(APIView):
    """Admin-only report list of all unavailable item flags, customer choices, and refund/adjustment states."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        qs = (
            OrderItemResolution.objects.select_related(
                "order",
                "order__table",
                "order__invoice",
                "reported_by",
                "resolved_by_admin",
            )
            .all()
            .order_by("-created_at")
        )
        decision = (request.query_params.get("decision") or "").strip().upper()
        if decision and decision != "ALL":
            qs = qs.filter(decision=decision)

        adj = (request.query_params.get("adjustment_status") or "").strip().upper()
        if adj and adj != "ALL":
            qs = qs.filter(adjustment_status=adj)

        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(order__order_number__icontains=search)
                | Q(original_item_name__icontains=search)
                | Q(replacement_item_name__icontains=search)
                | Q(order__customer_name__icontains=search)
                | Q(order__table__table_number__icontains=search)
            )
        return Response(OrderItemResolutionSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class AdminItemResolutionAcknowledgeView(APIView):
    """Admin endpoint to review and settle a REFUND_PENDING unavailable-item adjustment."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        serializer = AdminResolutionAcknowledgeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        resolution = acknowledge_admin_item_resolution(
            resolution_id=pk,
            admin_user=request.user,
            notes=serializer.validated_data.get("notes", ""),
            process_invoice_refund=serializer.validated_data.get("process_invoice_refund", False),
        )
        return Response(OrderItemResolutionSerializer(resolution).data, status=status.HTTP_200_OK)
