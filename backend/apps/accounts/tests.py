"""Unit tests for Phase 1 authentication and role-based permissions."""

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import User


class AccountsAuthTests(APITestCase):
    """Verify JWT login, refresh, logout, profile, and Admin vs Kitchen RBAC."""

    def setUp(self):
        self.admin_user = User.objects.create_user(
            username="admin1",
            email="admin@smartdine.in",
            password="StrongPass123!",
            full_name="Restaurant Owner",
            role=User.Role.ADMIN,
        )
        self.kitchen_user = User.objects.create_user(
            username="chef1",
            email="chef@smartdine.in",
            password="StrongPass123!",
            full_name="Head Chef",
            role=User.Role.KITCHEN,
        )

    def test_login_returns_jwt_and_role(self):
        response = self.client.post(
            reverse("auth-login"),
            {"username": "admin1", "password": "StrongPass123!"},
            format="json",
            HTTP_AUTHORIZATION="Bearer stale.invalid.token",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertEqual(response.data["user"]["role"], User.Role.ADMIN)

    def test_me_requires_auth_and_returns_profile(self):
        unauth = self.client.get(reverse("auth-me"))
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        login = self.client.post(
            reverse("auth-login"),
            {"username": "chef1", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        me = self.client.get(reverse("auth-me"))
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data["role"], User.Role.KITCHEN)

    def test_kitchen_cannot_access_admin_staff_endpoints(self):
        login = self.client.post(
            reverse("auth-login"),
            {"username": "chef1", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        response = self.client.get(reverse("staff-list-create"))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_create_and_deactivate_staff(self):
        login = self.client.post(
            reverse("auth-login"),
            {"username": "admin1", "password": "StrongPass123!"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

        create_resp = self.client.post(
            reverse("staff-list-create"),
            {
                "username": "chef2",
                "email": "chef2@smartdine.in",
                "full_name": "Sous Chef",
                "role": User.Role.KITCHEN,
                "password": "StrongPass123!",
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        staff_id = create_resp.data["id"]

        # Created Kitchen user can log in immediately
        kitchen_login = self.client.post(
            reverse("auth-login"),
            {"username": "chef2", "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(kitchen_login.status_code, status.HTTP_200_OK)
        self.assertEqual(kitchen_login.data["user"]["role"], User.Role.KITCHEN)

        # Admin can reset Kitchen password and Kitchen can log in with the new password
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        reset_resp = self.client.patch(
            reverse("staff-detail", args=[staff_id]),
            {"password": "UpdatedPass456!"},
            format="json",
        )
        self.assertEqual(reset_resp.status_code, status.HTTP_200_OK)
        new_login = self.client.post(
            reverse("auth-login"),
            {"username": "chef2", "password": "UpdatedPass456!"},
            format="json",
        )
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)

        delete_resp = self.client.delete(reverse("staff-detail", args=[staff_id]))
        self.assertEqual(delete_resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(User.objects.get(id=staff_id).is_active)

    def test_logout_blacklists_refresh_token(self):
        login = self.client.post(
            reverse("auth-login"),
            {"username": "admin1", "password": "StrongPass123!"},
            format="json",
        )
        access = login.data["access"]
        refresh = login.data["refresh"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        logout_resp = self.client.post(reverse("auth-logout"), {"refresh": refresh}, format="json")
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)

        refresh_resp = self.client.post(reverse("auth-refresh"), {"refresh": refresh}, format="json")
        self.assertEqual(refresh_resp.status_code, status.HTTP_401_UNAUTHORIZED)
