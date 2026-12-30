"""Unit tests for Phase 2 Table CRUD, secrets QR tokens, QR image generation, and GuestSession validation."""

import shutil
import tempfile
from datetime import timedelta

from django.db import IntegrityError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User

from .models import GuestSession, RestaurantTable


class TablesQRTests(APITestCase):
    """Verify Admin table CRUD, RBAC, QR tokens/images, and guest-session security."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_media, ignore_errors=True)

        self.admin = User.objects.create_user(
            username="admin_tbl",
            email="admin_tbl@smartdine.in",
            password="StrongPass123!",
            full_name="Admin User",
            role=User.Role.ADMIN,
        )
        self.kitchen = User.objects.create_user(
            username="kitchen_tbl",
            email="kitchen_tbl@smartdine.in",
            password="StrongPass123!",
            full_name="Kitchen User",
            role=User.Role.KITCHEN,
        )

    def _auth(self, user):
        self.client.force_authenticate(user=user)

    def test_kitchen_cannot_manage_tables(self):
        self._auth(self.kitchen)
        for method_name, url in [
            ("get", reverse("table-list-create")),
            ("post", reverse("table-list-create")),
        ]:
            resp = getattr(self.client, method_name)(url, {"table_number": "T-99"}, format="json")
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_unique_table_number_and_secure_qr_token(self):
        t1 = RestaurantTable.objects.create(table_number="T-01", capacity=4)
        self.assertNotEqual(str(t1.id), t1.qr_token)
        self.assertGreaterEqual(len(t1.qr_token), 24)

        with self.assertRaises(IntegrityError):
            RestaurantTable.objects.create(table_number="T-01", capacity=2)

    def test_admin_create_update_qr_rotation_download_and_delete(self):
        with override_settings(MEDIA_ROOT=self.temp_media, FRONTEND_BASE_URL="http://localhost:5173"):
            self._auth(self.admin)

            create_resp = self.client.post(
                reverse("table-list-create"),
                {"table_number": "T-10", "capacity": 6},
                format="json",
            )
            self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
            table_id = create_resp.data["id"]
            old_token = create_resp.data["qr_token"]

            self.assertEqual(create_resp.data["qr_path"], f"/m/{old_token}")
            self.assertEqual(create_resp.data["qr_url"], f"http://localhost:5173/m/{old_token}")
            self.assertTrue(create_resp.data["qr_code_image_url"])

            # Duplicate table_number via API returns 400.
            dup_resp = self.client.post(
                reverse("table-list-create"),
                {"table_number": "T-10", "capacity": 4},
                format="json",
            )
            self.assertEqual(dup_resp.status_code, status.HTTP_400_BAD_REQUEST)

            # Download QR PNG.
            download_resp = self.client.get(reverse("table-qr-download", args=[table_id]))
            self.assertEqual(download_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(download_resp["Content-Type"], "image/png")
            download_resp.close()

            # Rotate QR token.
            regen_resp = self.client.post(reverse("table-regenerate-qr", args=[table_id]))
            self.assertEqual(regen_resp.status_code, status.HTTP_200_OK)
            self.assertNotEqual(regen_resp.data["qr_token"], old_token)

            # Soft-deactivate via PATCH & re-activate via PATCH.
            deact_patch = self.client.patch(
                reverse("table-detail", args=[table_id]),
                {"is_active": False},
                format="json",
            )
            self.assertEqual(deact_patch.status_code, status.HTTP_200_OK)
            self.assertEqual(deact_patch.data["status"], RestaurantTable.Status.INACTIVE)

            act_patch = self.client.patch(
                reverse("table-detail", args=[table_id]),
                {"is_active": True},
                format="json",
            )
            self.assertEqual(act_patch.status_code, status.HTTP_200_OK)
            self.assertEqual(act_patch.data["status"], RestaurantTable.Status.AVAILABLE)

            # Soft-deactivate via DELETE.
            del_resp = self.client.delete(reverse("table-detail", args=[table_id]))
            self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)
            self.assertFalse(RestaurantTable.objects.get(id=table_id).is_active)

            # Hard-delete unused table via DELETE ?hard=true.
            hard_resp = self.client.delete(f"{reverse('table-detail', args=[table_id])}?hard=true")
            self.assertEqual(hard_resp.status_code, status.HTTP_204_NO_CONTENT)
            self.assertFalse(RestaurantTable.objects.filter(id=table_id).exists())

    def test_guest_session_creation_expiry_and_table_ownership(self):
        t1 = RestaurantTable.objects.create(table_number="T-21", capacity=4)
        t2 = RestaurantTable.objects.create(table_number="T-22", capacity=2)
        inactive_table = RestaurantTable.objects.create(
            table_number="T-23", capacity=4, is_active=False, status=RestaurantTable.Status.INACTIVE
        )

        # Invalid & inactive QR tokens are rejected.
        invalid_resp = self.client.post(reverse("public-guest-session-create", args=["nonexistent-token"]))
        self.assertEqual(invalid_resp.status_code, status.HTTP_404_NOT_FOUND)

        inactive_resp = self.client.post(
            reverse("public-guest-session-create", args=[inactive_table.qr_token])
        )
        self.assertEqual(inactive_resp.status_code, status.HTTP_404_NOT_FOUND)

        # Create valid guest session for T-21 (separate from qr_token).
        sess_resp = self.client.post(reverse("public-guest-session-create", args=[t1.qr_token]))
        self.assertEqual(sess_resp.status_code, status.HTTP_200_OK)
        token1 = sess_resp.data["guest_session_token"]
        self.assertNotEqual(token1, t1.qr_token)
        self.assertEqual(sess_resp.data["table"]["table_number"], "T-21")

        # Verify ownership succeeds for T-21 and fails for T-22.
        ok_verify = self.client.get(
            f"{reverse('public-guest-session-verify')}?qr_token={t1.qr_token}",
            HTTP_X_GUEST_SESSION=token1,
        )
        self.assertEqual(ok_verify.status_code, status.HTTP_200_OK)
        self.assertTrue(ok_verify.data["valid"])

        mismatch_verify = self.client.get(
            f"{reverse('public-guest-session-verify')}?qr_token={t2.qr_token}",
            HTTP_X_GUEST_SESSION=token1,
        )
        self.assertEqual(mismatch_verify.status_code, status.HTTP_403_FORBIDDEN)

        # Expired guest session is rejected.
        GuestSession.objects.filter(session_token=token1).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        expired_verify = self.client.get(
            reverse("public-guest-session-verify"),
            HTTP_X_GUEST_SESSION=token1,
        )
        self.assertEqual(expired_verify.status_code, status.HTTP_401_UNAUTHORIZED)
