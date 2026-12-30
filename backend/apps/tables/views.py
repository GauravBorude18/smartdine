"""Admin table/QR views and public guest-session endpoints."""

from django.db.models.deletion import ProtectedError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole

from .models import RestaurantTable
from .serializers import RestaurantTableSerializer
from .services import (
    create_or_validate_guest_session,
    generate_table_qr_image,
    regenerate_table_qr,
    validate_guest_session_token,
)


class TableListCreateView(generics.ListCreateAPIView):
    """List all restaurant tables or create a new table with an auto-generated QR code."""

    permission_classes = [IsAdminRole]
    serializer_class = RestaurantTableSerializer
    queryset = RestaurantTable.objects.select_related("assigned_waiter", "last_cleaned_by").all().order_by("table_number")

    def perform_create(self, serializer):
        table = serializer.save()
        generate_table_qr_image(table)
        if table.assigned_waiter_id:
            from apps.waiter.models import StaffAuditLog

            StaffAuditLog.objects.create(
                actor=self.request.user,
                actor_role=self.request.user.role,
                action="TABLE_ASSIGNED",
                table=table,
                details=f"Assigned Table {table.table_number} to Waiter @{table.assigned_waiter.username}",
            )


class TableDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update (including activate/deactivate & waiter assignment), or delete/deactivate a table."""

    permission_classes = [IsAdminRole]
    serializer_class = RestaurantTableSerializer
    queryset = RestaurantTable.objects.select_related("assigned_waiter", "last_cleaned_by").all()

    def perform_update(self, serializer):
        prev_waiter_id = serializer.instance.assigned_waiter_id
        table = serializer.save()
        if table.assigned_waiter_id != prev_waiter_id:
            from apps.realtime.broadcast import broadcast_table_event
            from apps.waiter.models import StaffAuditLog

            msg = (
                f"Table {table.table_number} assigned to @{table.assigned_waiter.username}"
                if table.assigned_waiter
                else f"Waiter unassigned from Table {table.table_number}"
            )
            StaffAuditLog.objects.create(
                actor=self.request.user,
                actor_role=self.request.user.role,
                action="TABLE_ASSIGNED",
                table=table,
                details=msg,
            )
            broadcast_table_event(table, "TABLE_ASSIGNED", msg)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        hard_delete = request.query_params.get("hard") == "true"

        if hard_delete:
            try:
                if instance.qr_code_image:
                    instance.qr_code_image.delete(save=False)
                instance.delete()
                return Response(status=status.HTTP_204_NO_CONTENT)
            except ProtectedError:
                return Response(
                    {"detail": "Table has existing orders and cannot be hard-deleted; deactivate it instead."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Default soft-deactivation protects historical orders while revoking guest sessions.
        instance.is_active = False
        instance.status = RestaurantTable.Status.INACTIVE
        instance.save(update_fields=["is_active", "status", "updated_at"])
        instance.guest_sessions.filter(is_active=True).update(is_active=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RegenerateTableQRView(APIView):
    """Rotate qr_token, invalidate old sessions, and rebuild the table's QR image."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        table = get_object_or_404(RestaurantTable, pk=pk)
        regenerate_table_qr(table)
        serializer = RestaurantTableSerializer(table, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class DownloadTableQRView(APIView):
    """Stream the table's printable QR PNG image as an attachment."""

    permission_classes = [IsAdminRole]

    def get(self, _request, pk):
        table = get_object_or_404(RestaurantTable, pk=pk)
        if not table.qr_code_image or not table.qr_code_image.storage.exists(table.qr_code_image.name):
            generate_table_qr_image(table)
        file_handle = table.qr_code_image.open("rb")
        response = FileResponse(file_handle, content_type="image/png")
        response["Content-Disposition"] = f'attachment; filename="SmartDine_Table_{table.table_number}_QR.png"'
        return response


class PublicGuestSessionCreateView(APIView):
    """Validate an active table QR token and issue/refresh a table-bound GuestSession."""

    permission_classes = [AllowAny]

    def _handle(self, request, qr_token):
        table = get_object_or_404(RestaurantTable, qr_token=qr_token, is_active=True)
        if table.status == RestaurantTable.Status.INACTIVE:
            return Response(
                {"detail": "This table is currently inactive."},
                status=status.HTTP_404_NOT_FOUND,
            )

        existing_token = request.headers.get("X-Guest-Session")
        session = create_or_validate_guest_session(table, existing_token=existing_token)
        return Response(
            {
                "table": {
                    "table_number": table.table_number,
                    "capacity": table.capacity,
                    "status": table.status,
                },
                "guest_session_token": session.session_token,
                "expires_at": session.expires_at,
            },
            status=status.HTTP_200_OK,
        )

    def get(self, request, qr_token):
        return self._handle(request, qr_token)

    def post(self, request, qr_token):
        return self._handle(request, qr_token)


class PublicGuestSessionVerifyView(APIView):
    """Verify an active guest session token's validity, expiry, and table ownership."""

    permission_classes = [AllowAny]

    def get(self, request):
        session_token = request.headers.get("X-Guest-Session")
        expected_qr = request.query_params.get("qr_token")
        session = validate_guest_session_token(session_token, expected_qr_token=expected_qr)
        return Response(
            {
                "valid": True,
                "table": {
                    "table_number": session.table.table_number,
                    "capacity": session.table.capacity,
                    "status": session.table.status,
                },
                "expires_at": session.expires_at,
            },
            status=status.HTTP_200_OK,
        )
