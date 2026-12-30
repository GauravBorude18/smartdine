"""API views for JWT authentication and Admin staff management."""

from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .models import User
from .permissions import IsAdminRole
from .serializers import (
    SmartDineTokenObtainPairSerializer,
    StaffCreateUpdateSerializer,
    UserProfileSerializer,
)


class LoginView(TokenObtainPairView):
    """Authenticate Admin/Kitchen staff and return JWT access + refresh tokens."""

    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = SmartDineTokenObtainPairSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class RefreshTokenView(TokenRefreshView):
    """Exchange a valid refresh token for a fresh access token."""

    permission_classes = [AllowAny]
    authentication_classes = []


class LogoutView(APIView):
    """Blacklist the provided refresh token to revoke session access."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"detail": "Refresh token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
        except TokenError:
            return Response(
                {"detail": "Invalid or expired refresh token."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)


class MeView(APIView):
    """Return the currently authenticated staff member's profile."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserProfileSerializer(request.user).data, status=status.HTTP_200_OK)


class StaffListCreateView(generics.ListCreateAPIView):
    """Admin-only endpoint to list or create Admin/Waiter/Kitchen staff accounts."""

    permission_classes = [IsAdminRole]
    serializer_class = StaffCreateUpdateSerializer

    def get_queryset(self):
        qs = User.objects.all().order_by("-created_at")
        role = (self.request.query_params.get("role") or "").strip().upper()
        if role in (User.Role.ADMIN, User.Role.WAITER, User.Role.KITCHEN):
            qs = qs.filter(role=role)
        active = self.request.query_params.get("is_active")
        if active in ("true", "false"):
            qs = qs.filter(is_active=(active == "true"))
        return qs


class StaffDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Admin-only endpoint to retrieve, update, or deactivate a staff account."""

    permission_classes = [IsAdminRole]
    serializer_class = StaffCreateUpdateSerializer
    queryset = User.objects.all()

    def perform_update(self, serializer):
        if serializer.instance == self.request.user and serializer.validated_data.get("is_active") is False:
            raise ValidationError({"is_active": "You cannot deactivate your own active Admin account."})
        serializer.save()

    def perform_destroy(self, instance):
        if instance == self.request.user:
            raise ValidationError({"detail": "You cannot delete your own active Admin account."})
        # Soft-deactivate rather than hard-deleting to preserve order/invoice audit FKs.
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])
