"""Unit and integration tests for Phase 4 customer ordering, security, and kitchen queue."""

import hashlib
import hmac
import json
import secrets
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.billing.models import Invoice, Payment, RestaurantSetting
from apps.loyalty.models import Customer, CustomerPhoneVerification, Discount
from apps.menu.models import Category, MenuItem
from apps.tables.models import GuestSession, RestaurantTable

from .models import Order, OrderItem, OrderItemResolution

User = get_user_model()


class CustomerOrderingTests(APITestCase):
    """Verify guest session binding, loyalty OTP requirement, pricing, dedup, and kitchen queue."""

    def setUp(self):
        cache.clear()
        self.table = RestaurantTable.objects.create(table_number="T-05", capacity=4)
        self.other_table = RestaurantTable.objects.create(table_number="T-06", capacity=4)
        self.cat = Category.objects.create(name="Starters", display_order=1)
        self.available_item = MenuItem.objects.create(
            category=self.cat,
            name="Veg Spring Roll",
            price=Decimal("180.00"),
            is_available=True,
        )
        self.unavailable_item = MenuItem.objects.create(
            category=self.cat,
            name="Sold Out Soup",
            price=Decimal("120.00"),
            is_available=False,
        )

        # Resolve valid guest sessions bound to tables
        t1_resp = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = t1_resp.data["guest_session_token"]

        t2_resp = self.client.get(reverse("public-table-resolve", args=[self.other_table.qr_token]))
        self.other_token = t2_resp.data["guest_session_token"]

        # Complete OTP verification for guest_token customer
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9876543210", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            otp = mock_send.call_args.args[1]

        verify = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9876543210",
                "otp": otp,
                "full_name": "Rohan Verma",
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.loyalty_token = verify.data["loyalty_session_token"]

        self.kitchen_user = User.objects.create_user(
            username="chef1",
            email="chef1@smartdine.local",
            password="KitchenUser!2026",
            role=User.Role.KITCHEN,
        )

    def test_qr_resolve_identifies_table_and_issues_guest_token(self):
        resp = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["table"]["table_number"], "T-05")
        self.assertTrue(len(resp.data["guest_session_token"]) == 64)

    def test_rejects_unauthenticated_loyalty_or_invalid_guest_or_wrong_table(self):
        payload = {
            "qr_token": str(self.table.qr_token),
            "items": [{"menu_item_id": self.available_item.id, "quantity": 1}],
        }

        # Missing loyalty OTP verification -> 401
        no_loyalty = self.client.post(
            reverse("public-order-list-create"),
            payload,
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(no_loyalty.status_code, status.HTTP_401_UNAUTHORIZED)

        # Fake guest token -> 401
        fake_guest = self.client.post(
            reverse("public-order-list-create"),
            payload,
            format="json",
            HTTP_X_GUEST_SESSION=secrets.token_hex(32),
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(fake_guest.status_code, status.HTTP_401_UNAUTHORIZED)

        # Guest token belongs to T-06, but payload specifies T-05 -> 403
        wrong_table = self.client.post(
            reverse("public-order-list-create"),
            payload,
            format="json",
            HTTP_X_GUEST_SESSION=self.other_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(wrong_table.status_code, status.HTTP_403_FORBIDDEN)

    def test_public_menu_rejects_unavailable_item_and_bad_quantity(self):
        menu_resp = self.client.get(reverse("public-menu-list"))
        self.assertEqual(menu_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(menu_resp.data["items"]), 1)
        self.assertEqual(menu_resp.data["items"][0]["id"], self.available_item.id)

        bad_order = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "items": [{"menu_item_id": self.unavailable_item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(bad_order.status_code, status.HTTP_400_BAD_REQUEST)

        bad_qty = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "items": [{"menu_item_id": self.available_item.id, "quantity": 0}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(bad_qty.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_duplicate_prevention_edit_cancel_and_kitchen_queue(self):
        req_id = "checkout-req-001"
        create_resp = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "notes": "Less oil",
                "client_request_id": req_id,
                "items": [
                    {
                        "menu_item_id": self.available_item.id,
                        "quantity": 2,
                        "price": "1.00",  # ignored by server
                    }
                ],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_resp.data["subtotal"], "360.00")
        self.assertEqual(create_resp.data["customer_name"], "Rohan Verma")
        order_id = create_resp.data["id"]

        # Replaying same client_request_id must prevent duplicate order creation.
        dup_resp = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "notes": "Less oil",
                "client_request_id": req_id,
                "items": [{"menu_item_id": self.available_item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(dup_resp.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Order.objects.count(), 1)

        # Another guest session cannot view, edit, or cancel this order.
        other_list = self.client.get(
            reverse("public-order-list-create"),
            HTTP_X_GUEST_SESSION=self.other_token,
        )
        self.assertEqual(other_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(other_list.data), 0)

        forbidden = self.client.patch(
            reverse("public-order-detail", args=[order_id]),
            {"items": [{"menu_item_id": self.available_item.id, "quantity": 1}]},
            format="json",
            HTTP_X_GUEST_SESSION=self.other_token,
        )
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Owner can edit while PENDING.
        edit_resp = self.client.patch(
            reverse("public-order-detail", args=[order_id]),
            {"items": [{"menu_item_id": self.available_item.id, "quantity": 3}], "notes": "Extra crispy"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(edit_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(edit_resp.data["subtotal"], "540.00")

        # Kitchen dashboard REST endpoint shows PENDING order without mobile_number PII.
        unauth_kitchen = self.client.get(reverse("kitchen-order-list"))
        self.assertEqual(unauth_kitchen.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.kitchen_user)
        kitchen_resp = self.client.get(reverse("kitchen-order-list"))
        self.assertEqual(kitchen_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(kitchen_resp.data), 1)
        self.assertEqual(kitchen_resp.data[0]["table_number"], "T-05")
        self.assertEqual(kitchen_resp.data[0]["customer_name"], "Rohan Verma")
        self.assertNotIn("mobile_number", kitchen_resp.data[0])
        self.client.force_authenticate(user=None)

        # Simulate Kitchen acceptance -> edit & cancel must now fail.
        Order.objects.filter(pk=order_id).update(status=Order.Status.ACCEPTED)
        locked_edit = self.client.patch(
            reverse("public-order-detail", args=[order_id]),
            {"notes": "Changed mind"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(locked_edit.status_code, status.HTTP_400_BAD_REQUEST)

        locked_cancel = self.client.delete(
            reverse("public-order-detail", args=[order_id]),
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(locked_cancel.status_code, status.HTTP_400_BAD_REQUEST)

        # New PENDING order can be cancelled cleanly by owner.
        second = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "client_request_id": "checkout-req-002",
                "items": [{"menu_item_id": self.available_item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        cancel_resp = self.client.delete(
            reverse("public-order-detail", args=[second.data["id"]]),
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_resp.data["detail"], "Order cancelled successfully")
        self.assertEqual(cancel_resp.data["order"]["status"], Order.Status.CANCELLED)
        self.assertIsNotNone(cancel_resp.data["order"]["cancelled_at"])

    def test_edit_pending_order_add_remove_quantity_and_recalculate_same_record(self):
        second_item = MenuItem.objects.create(
            category=self.cat,
            name="Masala Chai",
            price=Decimal("40.00"),
            is_available=True,
        )
        created = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "client_request_id": "edit-flow-001",
                "items": [{"menu_item_id": self.available_item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        order_id = created.data["id"]
        order_number = created.data["order_number"]

        # Update quantity + add another available item with client price ignored.
        added_edit = self.client.patch(
            reverse("public-order-detail", args=[order_id]),
            {
                "notes": "Serve hot",
                "items": [
                    {"menu_item_id": self.available_item.id, "quantity": 1, "price": "0.01"},
                    {"menu_item_id": second_item.id, "quantity": 3, "special_instructions": "Less sugar"},
                ],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(added_edit.status_code, status.HTTP_200_OK)
        self.assertEqual(added_edit.data["id"], order_id)
        self.assertEqual(added_edit.data["order_number"], order_number)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(added_edit.data["subtotal"], "300.00")
        self.assertEqual(added_edit.data["net_amount"], "300.00")
        self.assertEqual(len(added_edit.data["items"]), 2)
        self.assertEqual(added_edit.data["items"][1]["item_name_snapshot"], "Masala Chai")
        self.assertEqual(added_edit.data["items"][1]["unit_price_snapshot"], "40.00")
        self.assertEqual(added_edit.data["items"][1]["line_total"], "120.00")

        # Remove original item leaving only second_item qty 2.
        removed_edit = self.client.patch(
            reverse("public-order-detail", args=[order_id]),
            {
                "items": [{"menu_item_id": second_item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(removed_edit.status_code, status.HTTP_200_OK)
        self.assertEqual(removed_edit.data["id"], order_id)
        self.assertEqual(removed_edit.data["subtotal"], "80.00")
        self.assertEqual(len(removed_edit.data["items"]), 1)

        # Reject empty item list and unavailable additions cleanly.
        empty_edit = self.client.patch(
            reverse("public-order-detail", args=[order_id]),
            {"items": []},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(empty_edit.status_code, status.HTTP_400_BAD_REQUEST)

        unavailable_edit = self.client.patch(
            reverse("public-order-detail", args=[order_id]),
            {"items": [{"menu_item_id": self.unavailable_item.id, "quantity": 1}]},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(unavailable_edit.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cancel_soft_status_unauthorized_access_and_all_locked_statuses(self):
        created = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "client_request_id": "cancel-flow-001",
                "items": [{"menu_item_id": self.available_item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        order_id = created.data["id"]

        # Unauthorized guest session cannot retrieve, edit, or cancel.
        self.assertEqual(
            self.client.get(
                reverse("public-order-detail", args=[order_id]),
                HTTP_X_GUEST_SESSION=self.other_token,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.delete(
                reverse("public-order-detail", args=[order_id]),
                HTTP_X_GUEST_SESSION=self.other_token,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Kitchen acceptance race condition across ACCEPTED/PREPARING/READY/SERVED.
        for locked_status in (
            Order.Status.ACCEPTED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.SERVED,
        ):
            Order.objects.filter(pk=order_id).update(status=locked_status)
            edit_locked = self.client.patch(
                reverse("public-order-detail", args=[order_id]),
                {"notes": "Too late"},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            self.assertEqual(edit_locked.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("Order is already accepted by the kitchen.", str(edit_locked.data))

            cancel_locked = self.client.delete(
                reverse("public-order-detail", args=[order_id]),
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            self.assertEqual(cancel_locked.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("Order is already accepted by the kitchen.", str(cancel_locked.data))

        # Reset back to PENDING and cancel cleanly -> no physical delete, timestamp recorded.
        Order.objects.filter(pk=order_id).update(status=Order.Status.PENDING)
        cancel_ok = self.client.delete(
            reverse("public-order-detail", args=[order_id]),
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(cancel_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_ok.data["detail"], "Order cancelled successfully")

        order = Order.objects.get(pk=order_id)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertIsNotNone(order.cancelled_at)
        self.assertEqual(order.items.count(), 1)

        # Already cancelled order cannot be edited or cancelled again.
        self.assertEqual(
            self.client.patch(
                reverse("public-order-detail", args=[order_id]),
                {"notes": "Retry"},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.delete(
                reverse("public-order-detail", args=[order_id]),
                HTTP_X_GUEST_SESSION=self.guest_token,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )


class KitchenDashboardTests(APITestCase):
    """Verify Phase 5 Kitchen-only KDS permissions, status lifecycle, rejection reason, and Admin oversight."""

    def setUp(self):
        cache.clear()
        self.table = RestaurantTable.objects.create(table_number="T-10", capacity=4)
        self.cat = Category.objects.create(name="Mains", display_order=1)
        self.dish = MenuItem.objects.create(
            category=self.cat,
            name="Paneer Butter Masala",
            price=Decimal("260.00"),
            is_available=True,
        )
        self.customer = Customer.objects.create(
            mobile_number="+919822334455",
            full_name="Ananya Desai",
            is_phone_verified=True,
        )
        t_resp = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = t_resp.data["guest_session_token"]

        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9822334455", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            otp = mock_send.call_args.args[1]

        verify = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {"mobile_number": "9822334455", "otp": otp, "qr_token": self.table.qr_token},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.loyalty_token = verify.data["loyalty_session_token"]

        self.kitchen_user = User.objects.create_user(
            username="kds_chef",
            email="kds_chef@smartdine.local",
            password="KitchenUser!2026",
            full_name="Chef Vikram",
            role=User.Role.KITCHEN,
        )
        self.admin_user = User.objects.create_user(
            username="mgr_admin",
            email="mgr@smartdine.local",
            password="AdminUser!2026",
            full_name="Manager Priya",
            role=User.Role.ADMIN,
        )

    def _create_pending_order(self, req_id: str) -> int:
        resp = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": str(self.table.qr_token),
                "client_request_id": req_id,
                "notes": "Make it mild",
                "items": [
                    {
                        "menu_item_id": self.dish.id,
                        "quantity": 2,
                        "special_instructions": "No cream",
                    }
                ],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        return resp.data["id"]

    def test_role_permissions_kitchen_only_kds_and_admin_order_monitoring(self):
        order_id = self._create_pending_order("kds-perm-001")

        # Unauthenticated blocked
        self.assertEqual(self.client.get(reverse("kitchen-order-list")).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            self.client.patch(
                reverse("kitchen-order-status", args=[order_id]),
                {"status": "ACCEPTED"},
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # ADMIN is blocked from Kitchen-only KDS endpoints (Req #1)
        self.client.force_authenticate(user=self.admin_user)
        self.assertEqual(self.client.get(reverse("kitchen-order-list")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.patch(
                reverse("kitchen-order-status", args=[order_id]),
                {"status": "ACCEPTED"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # ADMIN retains full monitoring access via /api/v1/admin/orders/ (Req #10)
        admin_orders = self.client.get(reverse("admin-order-list"))
        self.assertEqual(admin_orders.status_code, status.HTTP_200_OK)
        self.assertEqual(len(admin_orders.data), 1)
        self.assertEqual(admin_orders.data[0]["customer_mobile"], "+919822334455")

        # KITCHEN cannot access /admin/orders/, CAN access /kitchen/orders/ without phone PII (Req #11)
        self.client.force_authenticate(user=self.kitchen_user)
        self.assertEqual(self.client.get(reverse("admin-order-list")).status_code, status.HTTP_403_FORBIDDEN)

        kds_orders = self.client.get(reverse("kitchen-order-list"))
        self.assertEqual(kds_orders.status_code, status.HTTP_200_OK)
        self.assertEqual(len(kds_orders.data), 1)
        row = kds_orders.data[0]
        self.assertEqual(row["table_number"], "T-10")
        self.assertEqual(row["items"][0]["item_name_snapshot"], "Paneer Butter Masala")
        self.assertEqual(row["items"][0]["quantity"], 2)
        self.assertEqual(row["items"][0]["special_instructions"], "No cream")
        self.assertNotIn("mobile_number", row)
        self.assertNotIn("customer_mobile", row)
        self.assertNotIn("guest_session_token", row)

    def test_accept_progression_duplicate_prevention_and_customer_locks(self):
        order_id = self._create_pending_order("kds-flow-001")
        self.client.force_authenticate(user=self.kitchen_user)

        # Cannot skip directly from PENDING to PREPARING or SERVED
        skip_resp = self.client.patch(
            reverse("kitchen-order-status", args=[order_id]),
            {"status": "PREPARING"},
            format="json",
        )
        self.assertEqual(skip_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Accept PENDING -> ACCEPTED records staff & timestamp
        acc_resp = self.client.patch(
            reverse("kitchen-order-status", args=[order_id]),
            {"status": "ACCEPTED"},
            format="json",
        )
        self.assertEqual(acc_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(acc_resp.data["status"], Order.Status.ACCEPTED)
        self.assertEqual(acc_resp.data["accepted_by_name"], "Chef Vikram")
        self.assertIsNotNone(acc_resp.data["accepted_at"])

        # Duplicate Accept must fail cleanly
        dup_acc = self.client.patch(
            reverse("kitchen-order-status", args=[order_id]),
            {"status": "ACCEPTED"},
            format="json",
        )
        self.assertEqual(dup_acc.status_code, status.HTTP_400_BAD_REQUEST)

        # Progress ACCEPTED -> PREPARING -> READY -> SERVED
        for next_status in (Order.Status.PREPARING, Order.Status.READY, Order.Status.SERVED):
            prog = self.client.patch(
                reverse("kitchen-order-status", args=[order_id]),
                {"status": next_status},
                format="json",
            )
            self.assertEqual(prog.status_code, status.HTTP_200_OK)
            self.assertEqual(prog.data["status"], next_status)

            # Customer edit & cancel remain locked in every post-acceptance status
            self.client.force_authenticate(user=None)
            self.assertEqual(
                self.client.patch(
                    reverse("public-order-detail", args=[order_id]),
                    {"notes": "Change please"},
                    format="json",
                    HTTP_X_GUEST_SESSION=self.guest_token,
                ).status_code,
                status.HTTP_400_BAD_REQUEST,
            )
            self.assertEqual(
                self.client.delete(
                    reverse("public-order-detail", args=[order_id]),
                    HTTP_X_GUEST_SESSION=self.guest_token,
                ).status_code,
                status.HTTP_400_BAD_REQUEST,
            )
            self.client.force_authenticate(user=self.kitchen_user)

        # Cannot transition out of SERVED
        rev_resp = self.client.patch(
            reverse("kitchen-order-status", args=[order_id]),
            {"status": "READY"},
            format="json",
        )
        self.assertEqual(rev_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reject_order_requires_reason_records_audit_and_blocks_further_transitions(self):
        order_id = self._create_pending_order("kds-rej-001")
        self.client.force_authenticate(user=self.kitchen_user)

        # Reject without reason -> 400
        no_reason = self.client.patch(
            reverse("kitchen-order-status", args=[order_id]),
            {"status": "REJECTED", "rejection_reason": "   "},
            format="json",
        )
        self.assertEqual(no_reason.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("rejection_reason", no_reason.data)

        # Reject with valid reason -> REJECTED + staff + reason + timestamp
        rej_resp = self.client.patch(
            reverse("kitchen-order-status", args=[order_id]),
            {"status": "REJECTED", "rejection_reason": "Fresh paneer sold out"},
            format="json",
        )
        self.assertEqual(rej_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(rej_resp.data["status"], Order.Status.REJECTED)
        self.assertEqual(rej_resp.data["rejected_by_name"], "Chef Vikram")
        self.assertEqual(rej_resp.data["rejection_reason"], "Fresh paneer sold out")
        self.assertIsNotNone(rej_resp.data["rejected_at"])

        # Cannot accept or re-reject a rejected order
        self.assertEqual(
            self.client.patch(
                reverse("kitchen-order-status", args=[order_id]),
                {"status": "ACCEPTED"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Customer sees rejection details via My Orders API and cannot edit/cancel it
        self.client.force_authenticate(user=None)
        cust_list = self.client.get(
            reverse("public-order-list-create"),
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(cust_list.status_code, status.HTTP_200_OK)
        self.assertEqual(cust_list.data[0]["status"], Order.Status.REJECTED)
        self.assertEqual(cust_list.data[0]["rejection_reason"], "Fresh paneer sold out")
        self.assertEqual(
            self.client.delete(
                reverse("public-order-detail", args=[order_id]),
                HTTP_X_GUEST_SESSION=self.guest_token,
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )


class UnavailableItemWorkflowTests(APITestCase):
    """Comprehensive tests for item-level Unavailable, Cancel, Replace, GST, Discount & Paid Refund handling."""

    def setUp(self):
        cache.clear()
        self.setting = RestaurantSetting.objects.create(
            restaurant_name="SmartDine Bistro",
            gstin="27AABCU9603R1ZM",
            default_cgst_rate=Decimal("2.50"),
            default_sgst_rate=Decimal("2.50"),
            gst_enabled=True,
        )
        self.table = RestaurantTable.objects.create(table_number="T-30", capacity=4)
        self.other_table = RestaurantTable.objects.create(table_number="T-31", capacity=4)

        self.cat = Category.objects.create(name="Curries & Sides", display_order=1)
        self.dish_paneer = MenuItem.objects.create(
            category=self.cat,
            name="Paneer Tikka",
            price=Decimal("200.00"),
            is_available=True,
        )
        self.dish_dal = MenuItem.objects.create(
            category=self.cat,
            name="Dal Tadka",
            price=Decimal("100.00"),
            is_available=True,
        )
        self.dish_higher = MenuItem.objects.create(
            category=self.cat,
            name="Malai Kofta Royale",
            price=Decimal("300.00"),
            is_available=True,
        )
        self.dish_lower = MenuItem.objects.create(
            category=self.cat,
            name="Jeera Rice",
            price=Decimal("120.00"),
            is_available=True,
        )

        self.kitchen_user = User.objects.create_user(
            username="item_chef",
            email="item_chef@smartdine.local",
            password="KitchenUser!2026",
            full_name="Chef Arjun",
            role=User.Role.KITCHEN,
        )
        self.admin_user = User.objects.create_user(
            username="item_admin",
            email="item_admin@smartdine.local",
            password="AdminUser!2026",
            full_name="Admin Meera",
            role=User.Role.ADMIN,
        )

        t1 = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = t1.data["guest_session_token"]
        t2 = self.client.get(reverse("public-table-resolve", args=[self.other_table.qr_token]))
        self.other_guest_token = t2.data["guest_session_token"]

        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9820012345", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            otp = mock_send.call_args.args[1]
        ver = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9820012345",
                "otp": otp,
                "full_name": "Rohan Joshi",
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.loyalty_token = ver.data["loyalty_session_token"]

    def _place_two_item_order(self, req_id: str, payment_mode: str = "AFTER_MEAL") -> dict:
        resp = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": req_id,
                "payment_mode": payment_mode,
                "items": [
                    {"menu_item_id": self.dish_paneer.id, "quantity": 1},
                    {"menu_item_id": self.dish_dal.id, "quantity": 1},
                ],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        return resp.data

    def test_kitchen_unavailable_item_cancel_recalculates_discount_gst_and_keeps_other_items(self):
        # 10% discount only valid with min_order_amount 250.00 -> holds on ₹300, drops on ₹100 after cancel
        now = timezone.now()
        Discount.objects.create(
            name="Order 250+ 10% Off",
            rule_type=Discount.RuleType.PROMOTIONAL,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            min_order_amount=Decimal("250.00"),
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=5),
            is_active=True,
        )

        order = self._place_two_item_order("unavail-cancel-1")
        self.assertEqual(order["subtotal"], "300.00")
        self.assertEqual(order["discount_amount"], "30.00")

        paneer_item = next(i for i in order["items"] if i["item_name_snapshot"] == "Paneer Tikka")
        dal_item = next(i for i in order["items"] if i["item_name_snapshot"] == "Dal Tadka")

        # Non-kitchen users cannot flag item unavailable (Sec check)
        self.client.force_authenticate(user=self.admin_user)
        self.assertEqual(
            self.client.post(
                reverse("kitchen-order-item-unavailable", args=[paneer_item["id"]]),
                {"reason_code": "OUT_OF_STOCK"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Kitchen marks Paneer Tikka unavailable; OTHER requires remarks
        self.client.force_authenticate(user=self.kitchen_user)
        bad_other = self.client.post(
            reverse("kitchen-order-item-unavailable", args=[paneer_item["id"]]),
            {"reason_code": "OTHER", "remarks": "  "},
            format="json",
        )
        self.assertEqual(bad_other.status_code, status.HTTP_400_BAD_REQUEST)

        mark_resp = self.client.post(
            reverse("kitchen-order-item-unavailable", args=[paneer_item["id"]]),
            {"reason_code": "OUT_OF_STOCK", "remarks": "Finished in evening rush"},
            format="json",
        )
        self.assertEqual(mark_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(mark_resp.data["has_unavailable_items"])

        # Other items continue processing through ACCEPTED -> PREPARING -> READY while Paneer is UNAVAILABLE!
        for st in (Order.Status.ACCEPTED, Order.Status.PREPARING, Order.Status.READY):
            step = self.client.patch(
                reverse("kitchen-order-status", args=[order["id"]]),
                {"status": st},
                format="json",
            )
            self.assertEqual(step.status_code, status.HTTP_200_OK)

        # Cannot mark Dal Tadka unavailable once it reached PREPARING/READY
        late_unavail = self.client.post(
            reverse("kitchen-order-item-unavailable", args=[dal_item["id"]]),
            {"reason_code": "OUT_OF_STOCK"},
            format="json",
        )
        self.assertEqual(late_unavail.status_code, status.HTTP_400_BAD_REQUEST)

        # Order cannot be marked SERVED while Paneer Tikka is still UNAVAILABLE awaiting decision!
        blocked_serve = self.client.patch(
            reverse("kitchen-order-status", args=[order["id"]]),
            {"status": Order.Status.SERVED},
            format="json",
        )
        self.assertEqual(blocked_serve.status_code, status.HTTP_400_BAD_REQUEST)

        # Unauthorized customer session cannot cancel/replace another table's item
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.post(
                reverse("public-order-item-cancel", args=[order["id"], paneer_item["id"]]),
                {},
                format="json",
                HTTP_X_GUEST_SESSION=self.other_guest_token,
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Correct customer confirms Cancel Item (Option A) -> subtotal drops to 100.00, 250+ discount dropped
        cancel_resp = self.client.post(
            reverse("public-order-item-cancel", args=[order["id"], paneer_item["id"]]),
            {},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(cancel_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(cancel_resp.data["order"]["subtotal"], "100.00")
        self.assertEqual(cancel_resp.data["order"]["discount_amount"], "0.00")
        self.assertEqual(cancel_resp.data["resolution"]["decision"], "CANCELLED")

        # Duplicate cancel rejected cleanly without double adjustment
        dup_cancel = self.client.post(
            reverse("public-order-item-cancel", args=[order["id"], paneer_item["id"]]),
            {},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(dup_cancel.status_code, status.HTTP_400_BAD_REQUEST)

        # Now Kitchen can serve Dal Tadka -> consolidated invoice bills ONLY served Dal Tadka (₹100 + 5% GST = ₹105.00)
        self.client.force_authenticate(user=self.kitchen_user)
        serve_ok = self.client.patch(
            reverse("kitchen-order-status", args=[order["id"]]),
            {"status": Order.Status.SERVED},
            format="json",
        )
        self.assertEqual(serve_ok.status_code, status.HTTP_200_OK)

        inv = Order.objects.get(pk=order["id"]).invoice
        self.assertIsNotNone(inv)
        self.assertEqual(inv.subtotal, Decimal("100.00"))
        self.assertEqual(inv.grand_total, Decimal("105.00"))
        self.assertEqual(len(inv.items_snapshot), 1)
        self.assertEqual(inv.items_snapshot[0]["name"], "Dal Tadka")

        # Kitchen cannot access Admin resolutions; Admin sees complete audit
        self.assertEqual(
            self.client.get(reverse("admin-item-resolution-list")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=self.admin_user)
        res_list = self.client.get(reverse("admin-item-resolution-list"))
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_list.data), 1)
        self.assertEqual(res_list.data[0]["reported_by_name"], "Chef Arjun")
        self.assertEqual(res_list.data[0]["decision"], "CANCELLED")

    def test_replace_higher_price_unavailable_candidate_and_replacement_serving_lock(self):
        order = self._place_two_item_order("unavail-replace-higher")
        paneer_item = next(i for i in order["items"] if i["item_name_snapshot"] == "Paneer Tikka")

        self.client.force_authenticate(user=self.kitchen_user)
        self.client.post(
            reverse("kitchen-order-item-unavailable", args=[paneer_item["id"]]),
            {"reason_code": "INGREDIENTS_NOT_AVAILABLE"},
            format="json",
        )
        for st in (Order.Status.ACCEPTED, Order.Status.PREPARING, Order.Status.READY):
            self.client.patch(
                reverse("kitchen-order-status", args=[order["id"]]),
                {"status": st},
                format="json",
            )
        self.client.force_authenticate(user=None)

        # Scenario 6: Replacement item becomes unavailable right before customer confirms
        self.dish_higher.is_available = False
        self.dish_higher.save(update_fields=["is_available"])
        unavail_cand = self.client.post(
            reverse("public-order-item-replace", args=[order["id"], paneer_item["id"]]),
            {"replacement_menu_item_id": self.dish_higher.id},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(unavail_cand.status_code, status.HTTP_400_BAD_REQUEST)

        # Re-enable higher-price item (₹300 vs ₹200 = +₹100 diff) and confirm replacement
        self.dish_higher.is_available = True
        self.dish_higher.save(update_fields=["is_available"])
        rep_ok = self.client.post(
            reverse("public-order-item-replace", args=[order["id"], paneer_item["id"]]),
            {"replacement_menu_item_id": self.dish_higher.id},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(rep_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(rep_ok.data["order"]["subtotal"], "400.00")
        self.assertEqual(rep_ok.data["resolution"]["decision"], "REPLACED")
        self.assertEqual(rep_ok.data["resolution"]["price_difference"], "100.00")
        self.assertEqual(rep_ok.data["resolution"]["adjustment_status"], "ADDITIONAL_DUE")

        # Duplicate replace fails cleanly
        dup_rep = self.client.post(
            reverse("public-order-item-replace", args=[order["id"], paneer_item["id"]]),
            {"replacement_menu_item_id": self.dish_lower.id},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(dup_rep.status_code, status.HTTP_400_BAD_REQUEST)

        # Order cannot become SERVED while newly added replacement item is still ACTIVE (not READY)!
        self.client.force_authenticate(user=self.kitchen_user)
        self.assertEqual(
            self.client.patch(
                reverse("kitchen-order-status", args=[order["id"]]),
                {"status": Order.Status.SERVED},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Kitchen steps replacement item ACTIVE -> PREPARING -> READY, then serves full order
        rep_item_id = rep_ok.data["resolution"]["replacement_order_item"]
        for item_st in (OrderItem.Status.PREPARING, OrderItem.Status.READY):
            self.assertEqual(
                self.client.patch(
                    reverse("kitchen-order-item-status", args=[rep_item_id]),
                    {"item_status": item_st},
                    format="json",
                ).status_code,
                status.HTTP_200_OK,
            )

        serve_done = self.client.patch(
            reverse("kitchen-order-status", args=[order["id"]]),
            {"status": Order.Status.SERVED},
            format="json",
        )
        self.assertEqual(serve_done.status_code, status.HTTP_200_OK)

        inv = Order.objects.get(pk=order["id"]).invoice
        # Dal (100) + Replacement Malai Kofta Royale (300) = 400 + 5% GST = 420.00
        self.assertEqual(inv.subtotal, Decimal("400.00"))
        self.assertEqual(inv.grand_total, Decimal("420.00"))
        self.assertEqual(inv.outstanding_amount, Decimal("420.00"))

    @override_settings(
        RAZORPAY_KEY_ID="rzp_test_key",
        RAZORPAY_KEY_SECRET="rzp_test_secret",
    )
    def test_already_paid_lower_price_replacement_and_all_cancelled_refund_pending(self):
        # Place ORDER_TIME order (₹200 + ₹100 = ₹300 -> ₹315.00 with 5% GST) and pay via Razorpay upfront
        order = self._place_two_item_order("unavail-prepaid-low", payment_mode="ORDER_TIME")
        mock_gw = Mock(status_code=200)
        mock_gw.json.return_value = {"id": "order_Prepay001"}
        with patch("apps.billing.services.requests.post", return_value=mock_gw):
            gw = self.client.post(
                reverse("public-razorpay-create-order"),
                {"order_id": order["id"]},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
                HTTP_X_LOYALTY_SESSION=self.loyalty_token,
            )
        self.assertEqual(gw.status_code, status.HTTP_200_OK)

        sig = hmac.new(
            b"rzp_test_secret",
            b"order_Prepay001|pay_Prepay001",
            hashlib.sha256,
        ).hexdigest()
        ver = self.client.post(
            reverse("public-razorpay-verify"),
            {
                "razorpay_order_id": "order_Prepay001",
                "razorpay_payment_id": "pay_Prepay001",
                "razorpay_signature": sig,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(ver.status_code, status.HTTP_200_OK)

        # Kitchen marks Paneer Tikka (₹200) unavailable; Customer replaces with lower-priced Jeera Rice (₹120)
        paneer_item = next(i for i in order["items"] if i["item_name_snapshot"] == "Paneer Tikka")
        dal_item = next(i for i in order["items"] if i["item_name_snapshot"] == "Dal Tadka")
        self.client.force_authenticate(user=self.kitchen_user)
        self.client.post(
            reverse("kitchen-order-item-unavailable", args=[paneer_item["id"]]),
            {"reason_code": "EQUIPMENT_ISSUE"},
            format="json",
        )
        self.client.force_authenticate(user=None)

        rep_low = self.client.post(
            reverse("public-order-item-replace", args=[order["id"], paneer_item["id"]]),
            {"replacement_menu_item_id": self.dish_lower.id},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(rep_low.status_code, status.HTTP_200_OK)
        # Updated subtotal = 120 + 100 = 220; with 5% GST = 231.00 vs 315.00 paid => ₹84.00 REFUND_PENDING!
        self.assertEqual(rep_low.data["resolution"]["price_difference"], "-80.00")
        self.assertEqual(rep_low.data["resolution"]["adjustment_status"], "REFUND_PENDING")
        self.assertEqual(rep_low.data["resolution"]["adjustment_amount"], "84.00")

        # Must NOT silently create a Payment(status=REFUNDED)!
        self.assertEqual(Payment.objects.filter(order_id=order["id"], status=Payment.Status.REFUNDED).count(), 0)
        self.assertEqual(Payment.objects.filter(order_id=order["id"], status=Payment.Status.PAID).count(), 1)

        # Serve remaining items -> Invoice shows grand_total=231.00, paid=315.00, outstanding=0.00
        self.client.force_authenticate(user=self.kitchen_user)
        for st in (Order.Status.ACCEPTED, Order.Status.PREPARING, Order.Status.READY, Order.Status.SERVED):
            self.client.patch(
                reverse("kitchen-order-status", args=[order["id"]]),
                {"status": st},
                format="json",
            )
        inv = Order.objects.get(pk=order["id"]).invoice
        self.assertEqual(inv.grand_total, Decimal("231.00"))
        self.assertEqual(inv.paid_amount, Decimal("315.00"))

        # Admin processes verified invoice refund -> settles REFUND_PENDING resolution cleanly
        self.client.force_authenticate(user=self.admin_user)
        res_id = rep_low.data["resolution"]["id"]
        settle = self.client.post(
            reverse("admin-item-resolution-acknowledge", args=[res_id]),
            {"process_invoice_refund": True, "notes": "Refunded ₹84 difference to customer"},
            format="json",
        )
        self.assertEqual(settle.status_code, status.HTTP_200_OK)
        self.assertEqual(settle.data["adjustment_status"], "SETTLED")
        inv.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal("231.00"))
        self.assertEqual(inv.outstanding_amount, Decimal("0.00"))

        # Test all-items-cancelled order edge case: Dal Tadka only -> unavailable -> customer cancels -> Order becomes CANCELLED
        self.client.force_authenticate(user=None)
        res_new = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        gt = res_new.data["guest_session_token"]
        cache.clear()
        CustomerPhoneVerification.objects.all().update(
            created_at=timezone.now() - timedelta(minutes=2)
        )
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as m2:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9820012345", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=gt,
            )
            otp2 = m2.call_args.args[1]
        v2 = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {"mobile_number": "9820012345", "otp": otp2, "qr_token": self.table.qr_token},
            format="json",
            HTTP_X_GUEST_SESSION=gt,
        )
        lt = v2.data["loyalty_session_token"]
        single_ord = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "all-cancel-1",
                "items": [{"menu_item_id": self.dish_dal.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=gt,
            HTTP_X_LOYALTY_SESSION=lt,
        )
        self.client.force_authenticate(user=self.kitchen_user)
        self.client.post(
            reverse("kitchen-order-item-unavailable", args=[single_ord.data["items"][0]["id"]]),
            {"reason_code": "TEMPORARILY_UNAVAILABLE"},
            format="json",
        )
        self.client.force_authenticate(user=None)
        all_c = self.client.post(
            reverse(
                "public-order-item-cancel",
                args=[single_ord.data["id"], single_ord.data["items"][0]["id"]],
            ),
            {},
            format="json",
            HTTP_X_GUEST_SESSION=gt,
        )
        self.assertEqual(all_c.status_code, status.HTTP_200_OK)
        self.assertEqual(all_c.data["order"]["status"], Order.Status.CANCELLED)
        self.assertEqual(all_c.data["order"]["net_amount"], "0.00")
