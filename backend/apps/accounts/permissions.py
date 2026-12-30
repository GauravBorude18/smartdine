"""Role-based DRF permission classes for SmartDine."""

from rest_framework.permissions import BasePermission

from .models import User


class IsAdminRole(BasePermission):
    """Allow access only to active authenticated users with ADMIN role."""

    message = "Admin privileges are required to perform this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.ADMIN
        )


class IsKitchenRole(BasePermission):
    """Allow access only to active authenticated users with KITCHEN role."""

    message = "Kitchen staff privileges are required to perform this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.KITCHEN
        )


class IsKitchenOrAdmin(BasePermission):
    """Allow access to active authenticated KITCHEN or ADMIN staff."""

    message = "Kitchen staff or Admin privileges are required."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in (User.Role.ADMIN, User.Role.KITCHEN)
        )


class IsWaiterRole(BasePermission):
    """Allow access only to active authenticated users with WAITER role."""

    message = "Waiter privileges are required to perform this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.WAITER
        )


class IsWaiterOrAdmin(BasePermission):
    """Allow access to active authenticated WAITER or ADMIN staff."""

    message = "Waiter or Admin privileges are required."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in (User.Role.ADMIN, User.Role.WAITER)
        )
