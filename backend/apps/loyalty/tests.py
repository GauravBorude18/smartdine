"""Tests for Phase 4 customer OTP verification, loyalty tokens, and profile audits."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.menu.models import Category, MenuItem
from apps.orders.models import Order
from apps.tables.models import RestaurantTable

from .models import (
    Customer,
    CustomerDiscountUsage,
    CustomerNameAudit,
    CustomerPhoneVerification,
    Discount,
)

User = get_user_model()


class LoyaltyOTPTests(APITestCase):
    """Verify OTP lifecycle, security guards, returning customer loading, and name audit."""

    def setUp(self):
        cache.clear()
        self.table = RestaurantTable.objects.create(table_number="T-01", capacity=4)
        self.other_table = RestaurantTable.objects.create(table_number="T-02", capacity=2)
        resolve_resp = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = resolve_resp.data["guest_session_token"]

        other_resp = self.client.get(reverse("public-table-resolve", args=[self.other_table.qr_token]))
        self.other_guest_token = other_resp.data["guest_session_token"]

    def test_first_time_customer_otp_never_leaks_otp_when_debug_false(self):
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            send_resp = self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9876543210", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
        self.assertEqual(send_resp.status_code, status.HTTP_200_OK)
        self.assertNotIn("dev_otp", send_resp.data)
        self.assertEqual(send_resp.data["masked_mobile"], "+91******3210")
        mock_send.assert_called_once()
        canonical_mobile, otp = mock_send.call_args.args
        self.assertEqual(canonical_mobile, "+919876543210")

        # First-time customer without full_name must fail without consuming OTP verification.
        missing_name_resp = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9876543210",
                "otp": otp,
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(missing_name_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("full_name", missing_name_resp.data)

        # Completing with full_name succeeds and creates verified Customer.
        verify_resp = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9876543210",
                "otp": otp,
                "full_name": "Aarav Sharma",
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(verify_resp.data["is_returning"])
        self.assertEqual(verify_resp.data["customer"]["full_name"], "Aarav Sharma")
        self.assertTrue(verify_resp.data["loyalty_session_token"])
        self.assertTrue(Customer.objects.filter(mobile_number="+919876543210").exists())

    @override_settings(DEBUG=True, OTP_PROVIDER="console")
    def test_returning_customer_loads_saved_name_and_updates_pending_orders_only(self):
        customer = Customer.objects.create(
            mobile_number="+919811122233",
            full_name="Meera Joshi",
            is_phone_verified=True,
        )
        send_resp = self.client.post(
            reverse("public-loyalty-send-otp"),
            {"mobile_number": "9811122233"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(send_resp.status_code, status.HTTP_200_OK)
        otp = send_resp.data["dev_otp"]

        verify_resp = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {"mobile_number": "9811122233", "otp": otp},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(verify_resp.data["is_returning"])
        self.assertEqual(verify_resp.data["customer"]["full_name"], "Meera Joshi")
        loyalty_token = verify_resp.data["loyalty_session_token"]

        cat = Category.objects.create(name="Mains", display_order=1)
        item = MenuItem.objects.create(category=cat, name="Paneer Tikka", price=Decimal("250.00"))
        pending_order = Order.objects.create(
            order_number="ORD-PEND-1",
            table=self.table,
            customer=customer,
            guest_session_token=self.guest_token,
            customer_name="Meera Joshi",
            status=Order.Status.PENDING,
            subtotal=Decimal("250.00"),
            net_amount=Decimal("250.00"),
        )
        accepted_order = Order.objects.create(
            order_number="ORD-ACC-1",
            table=self.table,
            customer=customer,
            guest_session_token=self.guest_token,
            customer_name="Meera Joshi",
            status=Order.Status.ACCEPTED,
            subtotal=item.price,
            net_amount=item.price,
        )

        # Updating profile name logs CustomerNameAudit and only touches PENDING orders.
        patch_resp = self.client.patch(
            reverse("public-loyalty-profile"),
            {"full_name": "Meera Kulkarni"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=loyalty_token,
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data["full_name"], "Meera Kulkarni")

        pending_order.refresh_from_db()
        accepted_order.refresh_from_db()
        self.assertEqual(pending_order.customer_name, "Meera Kulkarni")
        self.assertEqual(accepted_order.customer_name, "Meera Joshi")
        self.assertEqual(CustomerNameAudit.objects.filter(customer=customer).count(), 1)

        # Loyalty token bound to one guest session cannot be used from another guest session.
        hijack_resp = self.client.get(
            reverse("public-loyalty-profile"),
            HTTP_X_GUEST_SESSION=self.other_guest_token,
            HTTP_X_LOYALTY_SESSION=loyalty_token,
        )
        self.assertEqual(hijack_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_otp_cooldown_attempt_limit_expiry_and_invalid_mobile(self):
        bad_mobile = self.client.post(
            reverse("public-loyalty-send-otp"),
            {"mobile_number": "12345"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(bad_mobile.status_code, status.HTTP_400_BAD_REQUEST)

        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            first = self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9988776655"},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            self.assertEqual(first.status_code, status.HTTP_200_OK)
            otp = mock_send.call_args.args[1]

        # Immediate resend hits 60s cooldown.
        resend = self.client.post(
            reverse("public-loyalty-send-otp"),
            {"mobile_number": "9988776655"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(resend.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # Exceed 5 failed OTP attempts -> blocked even with real OTP afterwards.
        for _ in range(5):
            wrong = self.client.post(
                reverse("public-loyalty-verify-otp"),
                {"mobile_number": "9988776655", "otp": "000000", "full_name": "Test User"},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)

        locked = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {"mobile_number": "9988776655", "otp": otp, "full_name": "Test User"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(locked.status_code, status.HTTP_400_BAD_REQUEST)

        # Expiry test
        CustomerPhoneVerification.objects.filter(mobile_number="+919988776655").update(
            attempts=0,
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        expired = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {"mobile_number": "9988776655", "otp": otp, "full_name": "Test User"},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(expired.status_code, status.HTTP_400_BAD_REQUEST)


class DiscountAndLoyaltyTests(APITestCase):
    """Verify Phase 6 discount CRUD, eligibility tiers, caps, anti-stacking, and usage audit."""

    def setUp(self):
        cache.clear()
        self.admin_user = User.objects.create_user(
            username="disc_admin",
            email="disc_admin@smartdine.local",
            password="AdminUser!2026",
            full_name="Owner Admin",
            role=User.Role.ADMIN,
        )
        self.kitchen_user = User.objects.create_user(
            username="disc_chef",
            email="disc_chef@smartdine.local",
            password="KitchenUser!2026",
            full_name="Chef Staff",
            role=User.Role.KITCHEN,
        )
        self.table = RestaurantTable.objects.create(table_number="T-12", capacity=4)
        self.cat = Category.objects.create(name="Platters", display_order=1)
        self.item = MenuItem.objects.create(
            category=self.cat,
            name="Royal Thali",
            price=Decimal("400.00"),
            is_available=True,
        )

        res = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = res.data["guest_session_token"]

        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9812345678", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            otp = mock_send.call_args.args[1]

        verify = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9812345678",
                "otp": otp,
                "full_name": "Neha Patil",
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.loyalty_token = verify.data["loyalty_session_token"]
        self.customer = Customer.objects.get(mobile_number="+919812345678")

        now = timezone.now()
        self.first_disc = Discount.objects.create(
            name="Welcome 20% Off",
            promo_code="WELCOME20",
            rule_type=Discount.RuleType.FIRST_ORDER,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("20.00"),
            min_order_amount=Decimal("300.00"),
            max_discount_amount=Decimal("100.00"),
            min_completed_orders=0,
            max_completed_orders=0,
            per_customer_limit=1,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=7),
            is_active=True,
        )
        self.second_disc = Discount.objects.create(
            name="Second Visit Flat ₹120",
            promo_code="SECOND120",
            rule_type=Discount.RuleType.SECOND_ORDER,
            discount_type=Discount.DiscountType.FIXED,
            discount_value=Decimal("120.00"),
            min_order_amount=Decimal("400.00"),
            min_completed_orders=1,
            max_completed_orders=1,
            per_customer_limit=1,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=7),
            is_active=True,
        )
        self.repeat_disc = Discount.objects.create(
            name="Loyal Diner 15% Off",
            promo_code="REPEAT15",
            rule_type=Discount.RuleType.REPEAT_ORDER,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("15.00"),
            min_order_amount=Decimal("200.00"),
            max_discount_amount=Decimal("150.00"),
            min_completed_orders=2,
            per_customer_limit=5,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=7),
            is_active=True,
        )
        self.promo_disc = Discount.objects.create(
            name="Flat ₹50 Treat",
            promo_code="TREAT50",
            rule_type=Discount.RuleType.PROMOTIONAL,
            discount_type=Discount.DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            min_order_amount=Decimal("350.00"),
            per_customer_limit=2,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=7),
            is_active=True,
        )

    def test_admin_discount_crud_toggle_usage_and_role_permissions(self):
        # Unauthenticated and KITCHEN cannot access Admin discount endpoints
        self.assertEqual(
            self.client.get(reverse("admin-discount-list-create")).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.client.force_authenticate(user=self.kitchen_user)
        self.assertEqual(
            self.client.get(reverse("admin-discount-list-create")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse("admin-discount-usage-list")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # ADMIN can create, edit, toggle, and inspect usage
        self.client.force_authenticate(user=self.admin_user)
        now = timezone.now()
        create_resp = self.client.post(
            reverse("admin-discount-list-create"),
            {
                "name": "Weekend Special 10%",
                "promo_code": "wknd10",
                "description": "10% off above 500",
                "rule_type": "PROMOTIONAL",
                "discount_type": "PERCENTAGE",
                "discount_value": "10.00",
                "min_order_amount": "500.00",
                "max_discount_amount": "90.00",
                "per_customer_limit": 2,
                "valid_from": (now - timedelta(hours=1)).isoformat(),
                "valid_until": (now + timedelta(days=5)).isoformat(),
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        disc_id = create_resp.data["id"]
        self.assertEqual(create_resp.data["promo_code"], "WKND10")

        toggle_resp = self.client.patch(
            reverse("admin-discount-toggle", args=[disc_id]),
            {},
            format="json",
        )
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(toggle_resp.data["is_active"])

        edit_resp = self.client.patch(
            reverse("admin-discount-detail", args=[disc_id]),
            {"discount_value": "12.00", "is_active": True},
            format="json",
        )
        self.assertEqual(edit_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(edit_resp.data["discount_value"], "12.00")

        usage_resp = self.client.get(reverse("admin-discount-usage-detail", args=[disc_id]))
        self.assertEqual(usage_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(usage_resp.data, [])

    def test_single_best_discount_cap_min_subtotal_expired_inactive_and_no_stacking(self):
        # Cart subtotal = 2 * 400 = 800.00.
        # WELCOME20 => 20% of 800 = 160 capped at 100.00; TREAT50 => 50.00.
        # Best must be WELCOME20 (100.00 savings).
        preview = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table.qr_token,
                "items": [{"menu_item_id": self.item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(preview.status_code, status.HTTP_200_OK)
        self.assertEqual(preview.data["subtotal"], "800.00")
        self.assertEqual(preview.data["discount_amount"], "100.00")
        self.assertEqual(preview.data["net_amount"], "700.00")
        self.assertEqual(preview.data["applied_discount"]["id"], self.first_disc.id)

        # Stacking prevention: sending 2 discounts or discount_id + promo_code rejected
        stack_1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "stack-1",
                "discount_ids": [self.first_disc.id, self.promo_disc.id],
                "items": [{"menu_item_id": self.item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(stack_1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("stacking", str(stack_1.data).lower())

        # Below min_order_amount: set TREAT50 min_order_amount = 1000 and request it
        self.promo_disc.min_order_amount = Decimal("1000.00")
        self.promo_disc.save()
        low_sub = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table.qr_token,
                "promo_code": "TREAT50",
                "items": [{"menu_item_id": self.item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(low_sub.status_code, status.HTTP_400_BAD_REQUEST)

        # Expired and inactive discounts rejected cleanly
        self.promo_disc.min_order_amount = Decimal("100.00")
        self.promo_disc.is_active = False
        self.promo_disc.save()
        inactive_resp = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table.qr_token,
                "promo_code": "TREAT50",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(inactive_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("inactive", str(inactive_resp.data).lower())

        self.promo_disc.is_active = True
        self.promo_disc.valid_until = timezone.now() - timedelta(minutes=5)
        self.promo_disc.save()
        expired_resp = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table.qr_token,
                "promo_code": "TREAT50",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(expired_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expired", str(expired_resp.data).lower())

    def test_tier_progression_duplicate_redemption_and_release_on_cancel_or_reject(self):
        # 1st order: WELCOME20 applies (max cap 100 on 800 subtotal; 20% of 400 = 80.00 here)
        order_1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "tier-order-1",
                "discount_id": self.first_disc.id,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(order_1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(order_1.data["discount_amount"], "80.00")
        self.assertEqual(order_1.data["net_amount"], "320.00")
        usage_1 = CustomerDiscountUsage.objects.get(order_id=order_1.data["id"])
        self.assertEqual(usage_1.status, CustomerDiscountUsage.Status.APPLIED)

        # Duplicate redemption check while order_1 is PENDING: cannot claim WELCOME20 again
        dup_claim = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "tier-order-dup",
                "discount_id": self.first_disc.id,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(dup_claim.status_code, status.HTTP_400_BAD_REQUEST)

        # Cancel order_1 -> discount usage RELEASED, allowing WELCOME20 again
        cancel = self.client.delete(
            reverse("public-order-detail", args=[order_1.data["id"]]),
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.assertEqual(cancel.status_code, status.HTTP_200_OK)
        usage_1.refresh_from_db()
        self.assertEqual(usage_1.status, CustomerDiscountUsage.Status.RELEASED)
        self.first_disc.refresh_from_db()
        self.assertEqual(self.first_disc.current_usage_count, 0)

        # Re-order with WELCOME20 and mark ACCEPTED -> usage REDEEMED -> then SERVED
        order_2 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "tier-order-2",
                "discount_id": self.first_disc.id,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(order_2.status_code, status.HTTP_201_CREATED)
        oid_2 = order_2.data["id"]

        self.client.force_authenticate(user=self.kitchen_user)
        for next_status in (
            Order.Status.ACCEPTED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.SERVED,
        ):
            self.client.patch(
                reverse("kitchen-order-status", args=[oid_2]),
                {"status": next_status},
                format="json",
            )
        self.client.force_authenticate(user=None)

        usage_2 = CustomerDiscountUsage.objects.get(order_id=oid_2)
        self.assertEqual(usage_2.status, CustomerDiscountUsage.Status.REDEEMED)

        # SERVED but unpaid invoice must NOT count toward completed_orders_count
        unpaid_profile = self.client.get(
            reverse("public-loyalty-profile"),
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(unpaid_profile.data["completed_orders_count"], 0)

        # Once invoice for order_2 is paid -> completed_orders_count becomes 1 and table releases
        inv_2 = Order.objects.get(pk=oid_2).invoice
        self.client.force_authenticate(user=self.admin_user)
        pay_2 = self.client.post(
            reverse("billing-record-payment", args=[inv_2.id]),
            {"amount": str(inv_2.grand_total), "payment_method": "CASH"},
            format="json",
        )
        self.assertEqual(pay_2.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=None)

        # Returning diner scans QR & verifies OTP for Visit 2 after table release
        cache.clear()
        CustomerPhoneVerification.objects.all().update(
            created_at=timezone.now() - timedelta(minutes=2)
        )
        res_v2 = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = res_v2.data["guest_session_token"]
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send_v2:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9812345678", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            otp_v2 = mock_send_v2.call_args.args[1]
        verify_v2 = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9812345678",
                "otp": otp_v2,
                "full_name": "Neha Patil",
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.loyalty_token = verify_v2.data["loyalty_session_token"]

        # Now completed_orders_count == 1 -> FIRST_ORDER ineligible, SECOND_ORDER eligible (₹120 off)
        profile_resp = self.client.get(
            reverse("public-loyalty-profile"),
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(profile_resp.data["completed_orders_count"], 1)

        order_3 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "tier-order-3",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(order_3.status_code, status.HTTP_201_CREATED)
        self.assertEqual(order_3.data["applied_discount"], self.second_disc.id)
        self.assertEqual(order_3.data["discount_amount"], "120.00")

        # Complete order_3 as SERVED + PAID -> completed_orders_count == 2 -> REPEAT_ORDER eligible
        self.client.force_authenticate(user=self.kitchen_user)
        for next_status in (
            Order.Status.ACCEPTED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.SERVED,
        ):
            self.client.patch(
                reverse("kitchen-order-status", args=[order_3.data["id"]]),
                {"status": next_status},
                format="json",
            )
        inv_3 = Order.objects.get(pk=order_3.data["id"]).invoice
        self.client.force_authenticate(user=self.admin_user)
        self.client.post(
            reverse("billing-record-payment", args=[inv_3.id]),
            {"amount": str(inv_3.grand_total), "payment_method": "CASH"},
            format="json",
        )
        self.client.force_authenticate(user=None)

        # Returning diner scans QR & verifies OTP for Visit 3 after table release
        cache.clear()
        CustomerPhoneVerification.objects.all().update(
            created_at=timezone.now() - timedelta(minutes=2)
        )
        res_v3 = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = res_v3.data["guest_session_token"]
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send_v3:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9812345678", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            otp_v3 = mock_send_v3.call_args.args[1]
        verify_v3 = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9812345678",
                "otp": otp_v3,
                "full_name": "Neha Patil",
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.loyalty_token = verify_v3.data["loyalty_session_token"]

        # Cancelled / rejected orders must NOT bump completed count
        order_4 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "tier-order-4",
                "promo_code": "REPEAT15",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(order_4.status_code, status.HTTP_201_CREATED)
        self.assertEqual(order_4.data["applied_discount"], self.repeat_disc.id)
        self.assertEqual(order_4.data["discount_amount"], "60.00")

        # Kitchen rejects order_4 -> REPEAT15 usage RELEASED
        self.client.force_authenticate(user=self.kitchen_user)
        self.client.patch(
            reverse("kitchen-order-status", args=[order_4.data["id"]]),
            {"status": "REJECTED", "rejection_reason": "Thali unavailable"},
            format="json",
        )
        self.client.force_authenticate(user=None)
        usage_4 = CustomerDiscountUsage.objects.get(order_id=order_4.data["id"])
        self.assertEqual(usage_4.status, CustomerDiscountUsage.Status.RELEASED)


class CrossTableLoyaltyTests(APITestCase):
    """Ensure loyalty identity, completed-order counts, and discounts follow the customer across tables."""

    def setUp(self):
        cache.clear()
        self.admin_user = User.objects.create_user(
            username="cross_admin",
            email="cross_admin@smartdine.local",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.kitchen_user = User.objects.create_user(
            username="cross_kitchen",
            email="cross_kitchen@smartdine.local",
            password="Password123!",
            role=User.Role.KITCHEN,
        )
        self.table_1 = RestaurantTable.objects.create(table_number="T-01", capacity=4)
        self.table_5 = RestaurantTable.objects.create(table_number="T-05", capacity=4)
        self.table_3 = RestaurantTable.objects.create(table_number="T-03", capacity=4)

        self.cat = Category.objects.create(name="Platters", is_active=True)
        self.item = MenuItem.objects.create(
            category=self.cat,
            name="Royal Thali",
            price=Decimal("600.00"),
            food_type=MenuItem.FoodType.VEG,
            is_available=True,
            is_active=True,
        )

        now = timezone.now()
        self.first_disc = Discount.objects.create(
            name="First Visit 20%",
            rule_type=Discount.RuleType.FIRST_ORDER,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("20.00"),
            min_order_amount=Decimal("200.00"),
            max_discount_amount=Decimal("200.00"),
            min_completed_orders=0,
            max_completed_orders=0,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=30),
            is_active=True,
            per_customer_limit=1,
        )
        self.second_disc = Discount.objects.create(
            name="Second Visit ₹150",
            rule_type=Discount.RuleType.SECOND_ORDER,
            discount_type=Discount.DiscountType.FIXED,
            discount_value=Decimal("150.00"),
            min_order_amount=Decimal("500.00"),
            min_completed_orders=1,
            max_completed_orders=1,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=30),
            is_active=True,
            per_customer_limit=1,
        )
        self.repeat_disc = Discount.objects.create(
            name="Loyal Repeat 15%",
            rule_type=Discount.RuleType.REPEAT_ORDER,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("15.00"),
            min_order_amount=Decimal("500.00"),
            min_completed_orders=2,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=30),
            is_active=True,
            per_customer_limit=5,
        )

    def _start_table_session(self, table):
        res = self.client.get(reverse("public-table-resolve", args=[table.qr_token]))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res.data["guest_session_token"]

    def _verify_customer(self, table, guest_token, mobile_number, full_name=None):
        cache.clear()
        CustomerPhoneVerification.objects.all().update(
            created_at=timezone.now() - timedelta(minutes=2)
        )
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            send_resp = self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": mobile_number, "qr_token": table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=guest_token,
            )
            self.assertEqual(send_resp.status_code, status.HTTP_200_OK)
            otp_code = mock_send.call_args.args[1]

        payload = {
            "mobile_number": mobile_number,
            "otp": otp_code,
            "qr_token": table.qr_token,
        }
        if full_name:
            payload["full_name"] = full_name
        verify_resp = self.client.post(
            reverse("public-loyalty-verify-otp"),
            payload,
            format="json",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        return verify_resp.data

    def _complete_and_pay_order(self, order_id):
        self.client.force_authenticate(user=self.kitchen_user)
        for next_status in (
            Order.Status.ACCEPTED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.SERVED,
        ):
            res = self.client.patch(
                reverse("kitchen-order-status", args=[order_id]),
                {"status": next_status},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)
        inv = Order.objects.get(pk=order_id).invoice
        self.assertIsNotNone(inv)
        self.client.force_authenticate(user=self.admin_user)
        pay_res = self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": str(inv.grand_total), "payment_method": "CASH"},
            format="json",
        )
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=None)

    def test_cross_table_customer_reuse_and_loyalty_progression(self):
        # Visit 1 on Table T-01 -> creates Customer and gets FIRST_ORDER
        guest_t1 = self._start_table_session(self.table_1)
        v1 = self._verify_customer(self.table_1, guest_t1, "9876543210", "Rohan Verma")
        customer_id = v1["customer"]["id"]
        self.assertEqual(v1["customer"]["completed_orders_count"], 0)
        self.assertFalse(v1["is_returning"])

        order_1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "cross-t1-order",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(order_1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(order_1.data["applied_discount"], self.first_disc.id)
        self.assertEqual(order_1.data["discount_amount"], "120.00")
        self._complete_and_pay_order(order_1.data["id"])

        # Visit 2 on Table T-05 with formatted Indian number -> reuses SAME Customer ID and applies SECOND_ORDER
        guest_t5 = self._start_table_session(self.table_5)
        v2 = self._verify_customer(self.table_5, guest_t5, "+91 98765 43210")
        self.assertEqual(v2["customer"]["id"], customer_id)
        self.assertTrue(v2["is_returning"])
        self.assertEqual(v2["customer"]["completed_orders_count"], 1)

        # Loyalty profile lookup on T-05 must show global completed count and SECOND_ORDER eligibility
        profile_t5 = self.client.get(
            f"{reverse('public-loyalty-profile')}?qr_token={self.table_5.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(profile_t5.status_code, status.HTTP_200_OK)
        self.assertEqual(profile_t5.data["id"], customer_id)
        self.assertEqual(profile_t5.data["completed_orders_count"], 1)

        preview_t5 = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table_5.qr_token,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(preview_t5.status_code, status.HTTP_200_OK)
        self.assertEqual(preview_t5.data["applied_discount"]["id"], self.second_disc.id)
        self.assertEqual(preview_t5.data["discount_amount"], "150.00")

        order_2 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_5.qr_token,
                "client_request_id": "cross-t5-order",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(order_2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(order_2.data["applied_discount"], self.second_disc.id)
        self.assertEqual(order_2.data["discount_amount"], "150.00")
        self._complete_and_pay_order(order_2.data["id"])

        # Visit 3 on Table T-03 -> reuses SAME Customer ID, completed_orders_count == 2 -> applies REPEAT_ORDER
        guest_t3 = self._start_table_session(self.table_3)
        v3 = self._verify_customer(self.table_3, guest_t3, "919876543210")
        self.assertEqual(v3["customer"]["id"], customer_id)
        self.assertEqual(v3["customer"]["completed_orders_count"], 2)

        order_3 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_3.qr_token,
                "client_request_id": "cross-t3-order",
                "items": [{"menu_item_id": self.item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t3,
            HTTP_X_LOYALTY_SESSION=v3["loyalty_session_token"],
        )
        self.assertEqual(order_3.status_code, status.HTTP_201_CREATED)
        self.assertEqual(order_3.data["applied_discount"], self.repeat_disc.id)
        self.assertEqual(order_3.data["discount_amount"], "180.00")
        self.assertEqual(Customer.objects.filter(mobile_number="+919876543210").count(), 1)

    def test_new_mobile_creates_separate_customer_and_cross_customer_isolation(self):
        guest_t1 = self._start_table_session(self.table_1)
        v1 = self._verify_customer(self.table_1, guest_t1, "9876543210", "Rohan Verma")
        order_1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "iso-t1-order",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(order_1.status_code, status.HTTP_201_CREATED)

        # Different mobile on T-05 must create a distinct Customer with 0 completed orders
        guest_t5 = self._start_table_session(self.table_5)
        v2 = self._verify_customer(self.table_5, guest_t5, "9123456789", "Priya Nair")
        self.assertNotEqual(v1["customer"]["id"], v2["customer"]["id"])
        self.assertEqual(v2["customer"]["completed_orders_count"], 0)
        self.assertFalse(v2["is_returning"])

        # Customer 2 cannot read Customer 1's loyalty profile or order history across sessions
        mismatched_profile = self.client.get(
            f"{reverse('public-loyalty-profile')}?qr_token={self.table_5.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(mismatched_profile.status_code, status.HTTP_403_FORBIDDEN)

        t1_orders_from_t5 = self.client.get(
            f"{reverse('public-order-list-create')}?qr_token={self.table_1.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(t1_orders_from_t5.status_code, status.HTTP_403_FORBIDDEN)

    def test_duplicate_legacy_customer_variants_merge_safely_on_verify(self):
        from apps.billing.services import ensure_invoice_for_served_order
        from apps.orders.models import OrderItem

        # Simulate legacy duplicate variants stored prior to canonical normalization
        legacy_1 = Customer.objects.create(
            mobile_number="9811112222",
            full_name="Old Name",
            is_phone_verified=True,
        )
        legacy_2 = Customer.objects.create(
            mobile_number="919811112222",
            full_name="Latest Name",
            is_phone_verified=True,
        )
        guest_t1 = self._start_table_session(self.table_1)
        guest_t5 = self._start_table_session(self.table_5)

        o1 = Order.objects.create(
            order_number="ORD-LEG-001",
            table=self.table_1,
            guest_session_token=guest_t1,
            customer=legacy_1,
            customer_name="Old Name",
            subtotal=Decimal("600.00"),
            net_amount=Decimal("600.00"),
            status=Order.Status.PENDING,
        )
        o2 = Order.objects.create(
            order_number="ORD-LEG-002",
            table=self.table_5,
            guest_session_token=guest_t5,
            customer=legacy_2,
            customer_name="Latest Name",
            subtotal=Decimal("600.00"),
            net_amount=Decimal("600.00"),
            status=Order.Status.SERVED,
        )
        OrderItem.objects.create(
            order=o2,
            menu_item=self.item,
            item_name_snapshot=self.item.name,
            unit_price_snapshot=self.item.price,
            quantity=1,
            line_total=Decimal("600.00"),
            item_status=OrderItem.Status.SERVED,
        )

        inv = ensure_invoice_for_served_order(o2)
        self.client.force_authenticate(user=self.admin_user)
        self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": str(inv.grand_total), "payment_method": "CASH"},
            format="json",
        )
        self.client.force_authenticate(user=None)

        guest_t5_return = self._start_table_session(self.table_5)
        v = self._verify_customer(self.table_5, guest_t5_return, "9811112222")
        self.assertEqual(v["customer"]["id"], legacy_1.id)
        self.assertFalse(Customer.objects.filter(pk=legacy_2.id).exists())
        self.assertEqual(Order.objects.filter(customer_id=legacy_1.id).count(), 2)
        self.assertEqual(v["customer"]["completed_orders_count"], 1)
        o1.refresh_from_db()
        o2.refresh_from_db()
        self.assertEqual(o1.customer_id, legacy_1.id)
        self.assertEqual(o2.customer_id, legacy_1.id)

    def test_unpaid_cancelled_rejected_orders_excluded_and_limits_enforced(self):
        guest_t1 = self._start_table_session(self.table_1)
        v1 = self._verify_customer(self.table_1, guest_t1, "9898989898", "Amit Shah")

        # 1. Cancelled PENDING order must not count
        pending_cancel = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "unpaid-1",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(pending_cancel.status_code, status.HTTP_201_CREATED)
        cancel_res = self.client.delete(
            reverse("public-order-detail", args=[pending_cancel.data["id"]]),
            HTTP_X_GUEST_SESSION=guest_t1,
        )
        self.assertEqual(cancel_res.status_code, status.HTTP_200_OK)

        # 2. SERVED but unpaid order on Table T-05 must not count
        guest_t5 = self._start_table_session(self.table_5)
        v2 = self._verify_customer(self.table_5, guest_t5, "9898989898")
        served_unpaid = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_5.qr_token,
                "client_request_id": "unpaid-2",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(served_unpaid.status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(user=self.kitchen_user)
        for next_status in (
            Order.Status.ACCEPTED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.SERVED,
        ):
            self.client.patch(
                reverse("kitchen-order-status", args=[served_unpaid.data["id"]]),
                {"status": next_status},
                format="json",
            )
        self.client.force_authenticate(user=None)

        profile_after = self.client.get(
            f"{reverse('public-loyalty-profile')}?qr_token={self.table_5.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(profile_after.data["completed_orders_count"], 0)

        # Verify no-stacking guard & per-customer limit across tables
        no_stack = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_5.qr_token,
                "client_request_id": "unpaid-3",
                "discount_ids": [self.first_disc.id, self.second_disc.id],
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(no_stack.status_code, status.HTTP_400_BAD_REQUEST)

        # Per-customer limit=1 on first_disc blocks double redemption on Table T-03
        guest_t3 = self._start_table_session(self.table_3)
        v3 = self._verify_customer(self.table_3, guest_t3, "9898989898")
        dup_redeem = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_3.qr_token,
                "client_request_id": "unpaid-4",
                "discount_id": self.first_disc.id,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t3,
            HTTP_X_LOYALTY_SESSION=v3["loyalty_session_token"],
        )
        self.assertEqual(dup_redeem.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_eligible_offer_returns_zero_discount_best_auto_selected_and_admin_updates_apply(self):
        guest_t1 = self._start_table_session(self.table_1)
        v1 = self._verify_customer(self.table_1, guest_t1, "9700011223", "Kavita Joshi")

        # 1. Deactivate all discounts -> new customer must receive NO discount automatically
        Discount.objects.all().update(is_active=False)
        preview_none = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table_1.qr_token,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(preview_none.status_code, status.HTTP_200_OK)
        self.assertIsNone(preview_none.data["applied_discount"])
        self.assertEqual(preview_none.data["discount_amount"], "0.00")
        self.assertEqual(preview_none.data["net_amount"], "600.00")

        order_none = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "no-offer-1",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(order_none.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(order_none.data["applied_discount"])
        self.assertEqual(order_none.data["discount_amount"], "0.00")

        # Complete order_none so completed_orders_count == 1 (second order segment)
        self._complete_and_pay_order(order_none.data["id"])

        # 2. Admin activates SECOND_ORDER (₹150) AND creates a better PROMOTIONAL segment offer via Admin API (no promo code)
        self.client.force_authenticate(user=self.admin_user)
        toggle_resp = self.client.patch(
            reverse("admin-discount-toggle", args=[self.second_disc.id]),
            {"is_active": True},
            format="json",
        )
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)

        now = timezone.now()
        promo_create = self.client.post(
            reverse("admin-discount-list-create"),
            {
                "name": "Festival 25% Segment",
                "description": "Automatic segment promo for returning diners",
                "rule_type": "PROMOTIONAL",
                "discount_type": "PERCENTAGE",
                "discount_value": "25.00",
                "min_order_amount": "500.00",
                "max_discount_amount": "250.00",
                "min_completed_orders": 1,
                "max_completed_orders": 3,
                "per_customer_limit": 2,
                "valid_from": (now - timedelta(hours=1)).isoformat(),
                "valid_until": (now + timedelta(days=5)).isoformat(),
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(promo_create.status_code, status.HTTP_201_CREATED)
        promo_id = promo_create.data["id"]
        self.client.force_authenticate(user=None)

        # Returning customer on T-05: 25% of 1200 = ₹300 capped at ₹250 beats ₹150 automatically (no coupon code)
        guest_t5 = self._start_table_session(self.table_5)
        v2 = self._verify_customer(self.table_5, guest_t5, "9700011223")
        preview_best = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table_5.qr_token,
                "items": [{"menu_item_id": self.item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(preview_best.status_code, status.HTTP_200_OK)
        self.assertEqual(preview_best.data["applied_discount"]["id"], promo_id)
        self.assertEqual(preview_best.data["discount_amount"], "250.00")
        self.assertEqual(preview_best.data["net_amount"], "950.00")

        # 3. Admin updates segment promo value down to ₹50 -> SECOND_ORDER (₹150) becomes best offer immediately;
        # switching SECOND_ORDER -> PROMOTIONAL via PATCH must also clear old max_completed_orders=1 safely.
        self.client.force_authenticate(user=self.admin_user)
        patch_promo = self.client.patch(
            reverse("admin-discount-detail", args=[promo_id]),
            {"discount_type": "FIXED", "discount_value": "50.00"},
            format="json",
        )
        self.assertEqual(patch_promo.status_code, status.HTTP_200_OK)
        switch_tier = self.client.patch(
            reverse("admin-discount-detail", args=[self.first_disc.id]),
            {"rule_type": "PROMOTIONAL", "min_completed_orders": 0},
            format="json",
        )
        self.assertEqual(switch_tier.status_code, status.HTTP_200_OK)
        self.assertIsNone(switch_tier.data["max_completed_orders"])
        self.client.force_authenticate(user=None)

        preview_updated = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table_5.qr_token,
                "items": [{"menu_item_id": self.item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t5,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(preview_updated.status_code, status.HTTP_200_OK)
        self.assertEqual(preview_updated.data["applied_discount"]["id"], self.second_disc.id)
        self.assertEqual(preview_updated.data["discount_amount"], "150.00")


class AdminCouponAnalyticsTests(APITestCase):
    """Tests for Stage 8 Admin Coupon Analytics, Period Filters, Paid-Only Aggregation, and PDF/Excel Exports."""

    def setUp(self):
        cache.clear()
        self.admin_user = User.objects.create_user(
            username="analytics_admin",
            email="analytics_admin@smartdine.local",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.kitchen_user = User.objects.create_user(
            username="analytics_kitchen",
            email="analytics_kitchen@smartdine.local",
            password="Password123!",
            role=User.Role.KITCHEN,
        )
        self.table = RestaurantTable.objects.create(table_number="T-10", capacity=4)
        self.cat = Category.objects.create(name="Signature Meals", is_active=True)
        self.item = MenuItem.objects.create(
            category=self.cat,
            name="Chef Special",
            price=Decimal("1000.00"),
            food_type=MenuItem.FoodType.VEG,
            is_available=True,
            is_active=True,
        )

        now = timezone.now()
        self.coupon_used = Discount.objects.create(
            name="Festive Save 100",
            promo_code="SAVE100",
            rule_type=Discount.RuleType.PROMOTIONAL,
            discount_type=Discount.DiscountType.FIXED,
            discount_value=Decimal("100.00"),
            min_order_amount=Decimal("200.00"),
            min_completed_orders=0,
            valid_from=now - timedelta(days=40),
            valid_until=now + timedelta(days=10),
            is_active=True,
            per_customer_limit=5,
        )
        self.coupon_unused_active = Discount.objects.create(
            name="New Diner 15%",
            promo_code="NEW15",
            rule_type=Discount.RuleType.FIRST_ORDER,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("15.00"),
            min_order_amount=Decimal("300.00"),
            min_completed_orders=0,
            max_completed_orders=0,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=10),
            is_active=True,
            per_customer_limit=1,
        )
        self.coupon_inactive = Discount.objects.create(
            name="Paused Offer",
            promo_code="PAUSED50",
            rule_type=Discount.RuleType.PROMOTIONAL,
            discount_type=Discount.DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            min_order_amount=Decimal("100.00"),
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=10),
            is_active=False,
            per_customer_limit=1,
        )

        self.customer = Customer.objects.create(
            mobile_number="+919876543210",
            full_name="Ananya Deshmukh",
            is_phone_verified=True,
        )

    def _create_order_with_usage(self, *, order_number: str, discount: Discount, amount: Decimal, order_status: str, invoice_status: str | None, paid_at=None):
        from apps.billing.services import ensure_invoice_for_served_order
        from apps.orders.models import OrderItem

        order = Order.objects.create(
            order_number=order_number,
            table=self.table,
            guest_session_token=f"gst-{order_number}",
            customer=self.customer,
            customer_name=self.customer.full_name,
            applied_discount=discount,
            subtotal=Decimal("1000.00"),
            discount_amount=amount,
            net_amount=Decimal("1000.00") - amount,
            status=order_status,
        )
        OrderItem.objects.create(
            order=order,
            menu_item=self.item,
            item_name_snapshot=self.item.name,
            unit_price_snapshot=self.item.price,
            quantity=1,
            line_total=Decimal("1000.00"),
            item_status=OrderItem.Status.SERVED if order_status == Order.Status.SERVED else OrderItem.Status.ACTIVE,
        )
        usage_status = (
            CustomerDiscountUsage.Status.RELEASED
            if order_status in (Order.Status.CANCELLED, Order.Status.REJECTED)
            else CustomerDiscountUsage.Status.REDEEMED
        )
        usage = CustomerDiscountUsage.objects.create(
            customer=self.customer,
            discount=discount,
            order=order,
            discount_amount_applied=amount,
            status=usage_status,
        )
        if invoice_status is not None:
            inv = ensure_invoice_for_served_order(order)
            if invoice_status == "PAID":
                self.client.force_authenticate(user=self.admin_user)
                self.client.post(
                    reverse("billing-record-payment", args=[inv.id]),
                    {"amount": str(inv.grand_total), "payment_method": "CASH"},
                    format="json",
                )
                self.client.force_authenticate(user=None)
                if paid_at is not None:
                    inv.refresh_from_db()
                    inv.paid_at = paid_at
                    inv.save(update_fields=["paid_at"])
            elif invoice_status == "PARTIALLY_PAID":
                self.client.force_authenticate(user=self.admin_user)
                self.client.post(
                    reverse("billing-record-payment", args=[inv.id]),
                    {"amount": "100.00", "payment_method": "CASH"},
                    format="json",
                )
                self.client.force_authenticate(user=None)
        return order, usage

    def test_admin_only_authorization_enforced(self):
        unauth = self.client.get(reverse("admin-coupon-analytics"))
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.kitchen_user)
        kitchen_analytics = self.client.get(reverse("admin-coupon-analytics"))
        self.assertEqual(kitchen_analytics.status_code, status.HTTP_403_FORBIDDEN)
        kitchen_export = self.client.get(f"{reverse('admin-coupon-analytics-export')}?format=pdf")
        self.assertEqual(kitchen_export.status_code, status.HTTP_403_FORBIDDEN)

    def test_paid_only_aggregation_period_filters_and_pdf_excel_exports(self):
        import io
        import xml.etree.ElementTree as ET
        import zipfile

        now = timezone.localtime()
        # Paid today
        self._create_order_with_usage(
            order_number="ORD-ANA-TODAY",
            discount=self.coupon_used,
            amount=Decimal("100.00"),
            order_status=Order.Status.SERVED,
            invoice_status="PAID",
            paid_at=now - timedelta(minutes=10),
        )
        # Paid 4 days ago (weekly + monthly, NOT daily)
        self._create_order_with_usage(
            order_number="ORD-ANA-WEEK",
            discount=self.coupon_used,
            amount=Decimal("100.00"),
            order_status=Order.Status.SERVED,
            invoice_status="PAID",
            paid_at=now - timedelta(days=4),
        )
        # Paid 15 days ago (monthly ONLY, NOT daily or weekly)
        self._create_order_with_usage(
            order_number="ORD-ANA-MONTH",
            discount=self.coupon_used,
            amount=Decimal("100.00"),
            order_status=Order.Status.SERVED,
            invoice_status="PAID",
            paid_at=now - timedelta(days=15),
        )
        # Partially paid, unpaid served, and cancelled -> must NOT count toward analytics!
        self._create_order_with_usage(
            order_number="ORD-ANA-PARTIAL",
            discount=self.coupon_unused_active,
            amount=Decimal("150.00"),
            order_status=Order.Status.SERVED,
            invoice_status="PARTIALLY_PAID",
        )
        self._create_order_with_usage(
            order_number="ORD-ANA-CANCEL",
            discount=self.coupon_unused_active,
            amount=Decimal("150.00"),
            order_status=Order.Status.CANCELLED,
            invoice_status=None,
        )

        self.client.force_authenticate(user=self.admin_user)

        # ALL -> 3 coupons total, 2 active, 1 used, 2 unused, 3 paid redemptions, 300.00 total
        res_all = self.client.get(f"{reverse('admin-coupon-analytics')}?period=all")
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        self.assertEqual(res_all.data["summary"]["total_coupons"], 3)
        self.assertEqual(res_all.data["summary"]["active_coupons"], 2)
        self.assertEqual(res_all.data["summary"]["used_coupons"], 1)
        self.assertEqual(res_all.data["summary"]["unused_coupons"], 2)
        self.assertEqual(res_all.data["summary"]["completed_usage_count"], 3)
        self.assertEqual(res_all.data["summary"]["total_discount_amount"], "300.00")
        self.assertEqual(len(res_all.data["usage_history"]), 3)
        row_0 = res_all.data["usage_history"][0]
        self.assertEqual(row_0["coupon_code"], "SAVE100")
        self.assertEqual(row_0["customer_name"], "Ananya Deshmukh")
        self.assertEqual(row_0["customer_mobile"], "+91******3210")
        self.assertNotIn("9876543210", str(res_all.data))
        self.assertEqual(row_0["payment_status"], "PAID")

        # DAILY -> 1 paid redemption (100.00)
        res_daily = self.client.get(f"{reverse('admin-coupon-analytics')}?period=daily")
        self.assertEqual(res_daily.status_code, status.HTTP_200_OK)
        self.assertEqual(res_daily.data["summary"]["completed_usage_count"], 1)
        self.assertEqual(res_daily.data["summary"]["total_discount_amount"], "100.00")
        self.assertEqual(res_daily.data["usage_history"][0]["order_number"], "ORD-ANA-TODAY")

        # WEEKLY -> 2 paid redemptions (200.00)
        res_weekly = self.client.get(f"{reverse('admin-coupon-analytics')}?period=weekly")
        self.assertEqual(res_weekly.status_code, status.HTTP_200_OK)
        self.assertEqual(res_weekly.data["summary"]["completed_usage_count"], 2)
        self.assertEqual(res_weekly.data["summary"]["total_discount_amount"], "200.00")

        # MONTHLY -> 3 paid redemptions (300.00)
        res_monthly = self.client.get(f"{reverse('admin-coupon-analytics')}?period=monthly")
        self.assertEqual(res_monthly.status_code, status.HTTP_200_OK)
        self.assertEqual(res_monthly.data["summary"]["completed_usage_count"], 3)
        self.assertEqual(res_monthly.data["summary"]["total_discount_amount"], "300.00")

        # PDF Export
        pdf_res = self.client.get(f"{reverse('admin-coupon-analytics-export')}?format=pdf&period=weekly")
        self.assertEqual(pdf_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pdf_res["Content-Type"], "application/pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF-1."))

        # Excel (.xlsx) Export
        xlsx_res = self.client.get(f"{reverse('admin-coupon-analytics-export')}?format=excel&period=monthly")
        self.assertEqual(xlsx_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            xlsx_res["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        with zipfile.ZipFile(io.BytesIO(xlsx_res.content), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("xl/worksheets/sheet1.xml", names)
            self.assertIn("xl/worksheets/sheet2.xml", names)
            sheet2_xml = zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            ET.fromstring(sheet2_xml)
            self.assertIn("SAVE100", sheet2_xml)
            self.assertIn("ORD-ANA-MONTH", sheet2_xml)
            self.assertIn("+91******3210", sheet2_xml)
            self.assertNotIn("9876543210", sheet2_xml)


class RewardPointsSystemTests(APITestCase):
    """Tests for Stage 9 Loyalty & Reward Points earning, expiry, redemption, anti-stacking, GST & analytics."""

    def setUp(self):
        cache.clear()
        self.admin_user = User.objects.create_user(
            username="rew_admin",
            email="rew_admin@smartdine.local",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.kitchen_user = User.objects.create_user(
            username="rew_kitchen",
            email="rew_kitchen@smartdine.local",
            password="Password123!",
            role=User.Role.KITCHEN,
        )
        self.table_1 = RestaurantTable.objects.create(table_number="T-21", capacity=4)
        self.table_2 = RestaurantTable.objects.create(table_number="T-22", capacity=4)
        self.cat = Category.objects.create(name="Grills", is_active=True)
        self.item = MenuItem.objects.create(
            category=self.cat,
            name="Tandoori Platter",
            price=Decimal("1000.00"),
            food_type=MenuItem.FoodType.VEG,
            is_available=True,
            is_active=True,
        )

    def _start_session(self, table):
        res = self.client.get(reverse("public-table-resolve", args=[table.qr_token]))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res.data["guest_session_token"]

    def _verify_customer(self, table, guest_token, mobile, name=None):
        cache.clear()
        CustomerPhoneVerification.objects.all().update(
            created_at=timezone.now() - timedelta(minutes=2)
        )
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            send_resp = self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": mobile, "qr_token": table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=guest_token,
            )
            self.assertEqual(send_resp.status_code, status.HTTP_200_OK)
            otp_code = mock_send.call_args.args[1]
        payload = {"mobile_number": mobile, "otp": otp_code, "qr_token": table.qr_token}
        if name:
            payload["full_name"] = name
        res = self.client.post(
            reverse("public-loyalty-verify-otp"),
            payload,
            format="json",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res.data

    def test_admin_config_permissions_earning_only_on_paid_no_duplicates_and_expiry(self):
        from .models import RewardConfiguration, RewardTransaction
        from .rewards_service import award_points_for_paid_invoice

        # Permissions check
        self.assertEqual(self.client.get(reverse("admin-reward-config")).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(user=self.kitchen_user)
        self.assertEqual(self.client.get(reverse("admin-reward-config")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(reverse("admin-reward-analytics")).status_code, status.HTTP_403_FORBIDDEN)

        # Admin configures 10 pts / ₹100, ₹2/pt, min 20, max 200, expiry 30 days, no coupon stacking
        self.client.force_authenticate(user=self.admin_user)
        bad_cfg = self.client.patch(
            reverse("admin-reward-config"),
            {"min_redemption_points": 100, "max_redemption_points_per_order": 50},
            format="json",
        )
        self.assertEqual(bad_cfg.status_code, status.HTTP_400_BAD_REQUEST)

        cfg_res = self.client.put(
            reverse("admin-reward-config"),
            {
                "is_enabled": True,
                "points_per_100_rupees": "10.00",
                "point_value_rupees": "2.00",
                "min_redemption_points": 20,
                "max_redemption_points_per_order": 200,
                "reward_expiry_days": 30,
                "allow_stacking_with_coupons": False,
            },
            format="json",
        )
        self.assertEqual(cfg_res.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=None)

        guest_t1 = self._start_session(self.table_1)
        v1 = self._verify_customer(self.table_1, guest_t1, "9822233344", "Meera Kulkarni")

        # 1. Cancelled PENDING order -> 0 points
        o_cancel = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "rew-cancel-1",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        ).data
        self.client.delete(
            reverse("public-order-detail", args=[o_cancel["id"]]),
            HTTP_X_GUEST_SESSION=guest_t1,
        )

        # 2. Order served + PARTIALLY_PAID -> 0 points; then PAID -> earns 100 pts (10% of 1000 taxable)
        o_paid = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "rew-paid-1",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(o_paid.status_code, status.HTTP_201_CREATED)
        order_id = o_paid.data["id"]

        self.client.force_authenticate(user=self.kitchen_user)
        for st in (Order.Status.ACCEPTED, Order.Status.PREPARING, Order.Status.READY, Order.Status.SERVED):
            self.client.patch(reverse("kitchen-order-status", args=[order_id]), {"status": st}, format="json")
        self.client.force_authenticate(user=None)

        # Unpaid SERVED invoice -> still 0 pts
        rew_unpaid = self.client.get(
            f"{reverse('public-loyalty-rewards')}?qr_token={self.table_1.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(rew_unpaid.status_code, status.HTTP_200_OK)
        self.assertEqual(rew_unpaid.data["available_points"], 0)

        inv = Order.objects.get(pk=order_id).invoice
        self.client.force_authenticate(user=self.admin_user)
        self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": "200.00", "payment_method": "CASH"},
            format="json",
        )
        self.client.force_authenticate(user=None)

        # Partially paid -> STILL 0 points!
        rew_partial = self.client.get(
            f"{reverse('public-loyalty-rewards')}?qr_token={self.table_1.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(rew_partial.data["available_points"], 0)

        # Pay remaining balance in full -> triggers award_points_for_paid_invoice ONCE (100 pts)
        inv.refresh_from_db()
        self.client.force_authenticate(user=self.admin_user)
        self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": str(inv.outstanding_amount), "payment_method": "UPI"},
            format="json",
        )
        self.client.force_authenticate(user=None)

        # Calling award again directly must remain idempotent
        inv.refresh_from_db()
        award_points_for_paid_invoice(inv)
        self.assertEqual(
            RewardTransaction.objects.filter(invoice=inv, transaction_type=RewardTransaction.TransactionType.EARNED).count(),
            1,
        )

        # Verify on another table (Table 2) -> customer sees 100 pts globally!
        guest_t2 = self._start_session(self.table_2)
        v2 = self._verify_customer(self.table_2, guest_t2, "9822233344")
        self.assertEqual(v2["reward_summary"]["available_points"], 100)
        self.assertEqual(v2["reward_summary"]["earned_points"], 100)
        self.assertEqual(v2["reward_summary"]["available_rupee_value"], "200.00")

        # Overdue expiry reduces balance to 0 cleanly
        tx_lot = RewardTransaction.objects.get(invoice=inv, transaction_type=RewardTransaction.TransactionType.EARNED)
        tx_lot.expires_at = timezone.now() - timedelta(hours=1)
        tx_lot.save(update_fields=["expires_at"])

        rew_after_exp = self.client.get(
            f"{reverse('public-loyalty-rewards')}?qr_token={self.table_2.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t2,
            HTTP_X_LOYALTY_SESSION=v2["loyalty_session_token"],
        )
        self.assertEqual(rew_after_exp.data["available_points"], 0)
        self.assertEqual(rew_after_exp.data["expired_points"], 100)

    def test_redemption_anti_stacking_gst_invoice_cancellation_reversal_and_admin_analytics(self):
        from .models import RewardConfiguration, RewardTransaction

        now = timezone.now()
        RewardConfiguration.objects.create(
            is_enabled=True,
            points_per_100_rupees=Decimal("10.00"),
            point_value_rupees=Decimal("2.00"),
            min_redemption_points=20,
            max_redemption_points_per_order=150,
            reward_expiry_days=60,
            allow_stacking_with_coupons=False,
        )
        promo = Discount.objects.create(
            name="Save 10%",
            promo_code="SAVE10",
            rule_type=Discount.RuleType.PROMOTIONAL,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            min_order_amount=Decimal("200.00"),
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=10),
            is_active=True,
            per_customer_limit=5,
        )
        cust = Customer.objects.create(
            mobile_number="+919833344455",
            full_name="Vikram Sen",
            is_phone_verified=True,
        )
        RewardTransaction.objects.create(
            customer=cust,
            transaction_type=RewardTransaction.TransactionType.EARNED,
            points=100,
            points_delta=100,
            remaining_points=100,
            rupee_value=Decimal("200.00"),
            expires_at=now + timedelta(days=30),
            idempotency_key="SEED_VIKRAM_100",
            notes="Seeded reward lot",
        )

        guest_t1 = self._start_session(self.table_1)
        v1 = self._verify_customer(self.table_1, guest_t1, "9833344455")

        # 1. Validation & Anti-Stacking guards
        stack_fail = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "stack-fail-1",
                "discount_id": promo.id,
                "redeem_points": 50,
                "skip_discount": False,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(stack_fail.status_code, status.HTTP_400_BAD_REQUEST)

        # Below minimum / over balance rejected
        below_min = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table_1.qr_token,
                "skip_discount": True,
                "redeem_points": 10,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(below_min.status_code, status.HTTP_400_BAD_REQUEST)

        over_bal = self.client.post(
            reverse("public-order-discount-preview"),
            {
                "qr_token": self.table_1.qr_token,
                "skip_discount": True,
                "redeem_points": 120,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(over_bal.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Redeem 50 pts (₹100) cleanly on a PENDING order, then cancel -> points restored!
        o_redeem_cancel = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "redeem-cancel-1",
                "skip_discount": True,
                "redeem_points": 50,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(o_redeem_cancel.status_code, status.HTTP_201_CREATED)
        self.assertEqual(o_redeem_cancel.data["points_redeemed"], 50)
        self.assertEqual(o_redeem_cancel.data["points_discount_amount"], "100.00")
        self.assertEqual(o_redeem_cancel.data["net_amount"], "900.00")

        # Balance drops to 50 while PENDING
        rew_mid = self.client.get(
            f"{reverse('public-loyalty-rewards')}?qr_token={self.table_1.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(rew_mid.data["available_points"], 50)

        # Cancel order -> 50 pts released back -> balance restored to 100
        self.client.delete(
            reverse("public-order-detail", args=[o_redeem_cancel.data["id"]]),
            HTTP_X_GUEST_SESSION=guest_t1,
        )
        rew_restored = self.client.get(
            f"{reverse('public-loyalty-rewards')}?qr_token={self.table_1.qr_token}",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(rew_restored.data["available_points"], 100)

        # 3. Place final order redeeming 50 pts (₹100) -> Serve -> GST Invoice reflects points discount -> Pay -> Earns 90 pts
        o_final = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table_1.qr_token,
                "client_request_id": "redeem-final-1",
                "skip_discount": True,
                "redeem_points": 50,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_t1,
            HTTP_X_LOYALTY_SESSION=v1["loyalty_session_token"],
        )
        self.assertEqual(o_final.status_code, status.HTTP_201_CREATED)
        final_id = o_final.data["id"]

        self.client.force_authenticate(user=self.kitchen_user)
        for st in (Order.Status.ACCEPTED, Order.Status.PREPARING, Order.Status.READY, Order.Status.SERVED):
            self.client.patch(reverse("kitchen-order-status", args=[final_id]), {"status": st}, format="json")
        self.client.force_authenticate(user=None)

        inv = Order.objects.get(pk=final_id).invoice
        self.assertEqual(inv.points_redeemed, 50)
        self.assertEqual(inv.points_discount_amount, Decimal("100.00"))
        self.assertEqual(inv.taxable_amount, Decimal("900.00"))
        # Default 2.5% CGST + 2.5% SGST of 900.00 = 22.50 + 22.50 -> 945.00 grand total
        self.assertEqual(inv.cgst_amount, Decimal("22.50"))
        self.assertEqual(inv.sgst_amount, Decimal("22.50"))
        self.assertEqual(inv.grand_total, Decimal("945.00"))

        self.client.force_authenticate(user=self.admin_user)
        self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": "945.00", "payment_method": "CASH"},
            format="json",
        )
        # Paid 900.00 taxable -> earns 90 pts! Remaining 50 + 90 earned = 140 pts available
        analytics_res = self.client.get(f"{reverse('admin-reward-analytics')}?period=daily")
        self.assertEqual(analytics_res.status_code, status.HTTP_200_OK)
        self.assertEqual(analytics_res.data["summary"]["total_earned_points"], 190)
        self.assertEqual(analytics_res.data["summary"]["total_redeemed_points"], 50)
        self.assertEqual(analytics_res.data["summary"]["outstanding_points_liability"], 140)
        self.assertEqual(analytics_res.data["summary"]["total_redeemed_rupee_value"], "100.00")
        self.assertNotIn("9833344455", str(analytics_res.data))


class GuestConversionAndGuestFlowTests(APITestCase):
    """Tests for Guest Conversion Banner Config, Guest Ordering without OTP, and Registered Offer Conditions."""

    def setUp(self):
        cache.clear()
        self.admin_user = User.objects.create_user(
            username="guest_admin",
            email="guest_admin@smartdine.local",
            password="Password123!",
            role=User.Role.ADMIN,
        )
        self.kitchen_user = User.objects.create_user(
            username="guest_kitchen",
            email="guest_kitchen@smartdine.local",
            password="Password123!",
            role=User.Role.KITCHEN,
        )
        self.table = RestaurantTable.objects.create(table_number="T-31", capacity=4)
        self.cat = Category.objects.create(name="Bowls", is_active=True)
        self.item = MenuItem.objects.create(
            category=self.cat,
            name="Paneer Bowl",
            price=Decimal("400.00"),
            food_type=MenuItem.FoodType.VEG,
            is_available=True,
            is_active=True,
        )

    def _start_guest(self):
        res = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res.data["guest_session_token"]

    def test_guest_conversion_offer_admin_config_and_fallback_when_no_offer(self):
        guest_token = self._start_guest()

        # 1. No Admin next-order offer configured -> general message only, has_active_offer=False
        empty_res = self.client.get(
            f"{reverse('public-loyalty-conversion-offer')}?qr_token={self.table.qr_token}",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(empty_res.status_code, status.HTTP_200_OK)
        self.assertFalse(empty_res.data["has_active_offer"])
        self.assertIsNone(empty_res.data["offer"])
        self.assertIn("Unlock Exclusive Benefits", empty_res.data["promotional_title"])

        # 2. Admin creates an approved offer (min_order_amount=500.00) and custom conversion copy
        now = timezone.now()
        self.client.force_authenticate(user=self.admin_user)
        offer_res = self.client.post(
            reverse("admin-discount-list-create"),
            {
                "name": "Welcome 15% Bonus",
                "description": "15% off first registered order above ₹500",
                "rule_type": "FIRST_ORDER",
                "discount_type": "PERCENTAGE",
                "discount_value": "15.00",
                "min_order_amount": "500.00",
                "max_discount_amount": "150.00",
                "per_customer_limit": 1,
                "valid_from": (now - timedelta(hours=1)).isoformat(),
                "valid_until": (now + timedelta(days=7)).isoformat(),
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(offer_res.status_code, status.HTTP_201_CREATED)
        offer_id = offer_res.data["id"]

        cfg_res = self.client.patch(
            reverse("admin-reward-config"),
            {
                "guest_conversion_title": "Join SmartDine VIP!",
                "guest_conversion_message": "Sign in via OTP to unlock exclusive member rewards.",
                "featured_conversion_discount": offer_id,
            },
            format="json",
        )
        self.assertEqual(cfg_res.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=None)

        # Guest conversion endpoint now reflects exact Admin-approved offer
        active_res = self.client.get(
            f"{reverse('public-loyalty-conversion-offer')}?qr_token={self.table.qr_token}",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(active_res.status_code, status.HTTP_200_OK)
        self.assertTrue(active_res.data["has_active_offer"])
        self.assertEqual(active_res.data["promotional_title"], "Join SmartDine VIP!")
        self.assertEqual(active_res.data["offer"]["discount_value"], "15.00")
        self.assertEqual(active_res.data["offer"]["min_order_amount"], "500.00")

        # Deactivating the approved offer immediately suppresses the discount promise
        self.client.force_authenticate(user=self.admin_user)
        self.client.patch(
            reverse("admin-discount-toggle", args=[offer_id]),
            {"is_active": False},
            format="json",
        )
        self.client.force_authenticate(user=None)
        deact_res = self.client.get(
            f"{reverse('public-loyalty-conversion-offer')}?qr_token={self.table.qr_token}",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertFalse(deact_res.data["has_active_offer"])
        self.assertIsNone(deact_res.data["offer"])

    def test_guest_ordering_without_otp_and_registered_otp_requires_offer_conditions(self):
        now = timezone.now()
        Discount.objects.create(
            name="Min 600 Welcome",
            rule_type=Discount.RuleType.FIRST_ORDER,
            discount_type=Discount.DiscountType.FIXED,
            discount_value=Decimal("100.00"),
            min_order_amount=Decimal("600.00"),
            min_completed_orders=0,
            max_completed_orders=0,
            valid_from=now - timedelta(hours=1),
            valid_until=now + timedelta(days=5),
            is_active=True,
            per_customer_limit=1,
        )

        # Flow A: Guest ordering without OTP
        guest_token = self._start_guest()

        # Cannot apply discounts/points as guest
        guest_disc_blocked = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "continue_as_guest": True,
                "redeem_points": 10,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(guest_disc_blocked.status_code, status.HTTP_400_BAD_REQUEST)

        # Unauthenticated call without continue_as_guest still rejected with 401
        raw_unauth = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(raw_unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        # Clean guest order succeeds without OTP!
        guest_order = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "continue_as_guest": True,
                "customer_name": "Walk-in Diner",
                "client_request_id": "guest-ord-1",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(guest_order.status_code, status.HTTP_201_CREATED)
        self.assertEqual(guest_order.data["customer_name"], "Walk-in Diner")
        self.assertIsNone(guest_order.data["customer_id"])
        self.assertEqual(guest_order.data["discount_amount"], "0.00")
        self.assertEqual(guest_order.data["net_amount"], "400.00")

        # Guest can serve + consolidate/view invoice without OTP
        self.client.force_authenticate(user=self.kitchen_user)
        for st in (Order.Status.ACCEPTED, Order.Status.PREPARING, Order.Status.READY, Order.Status.SERVED):
            self.client.patch(
                reverse("kitchen-order-status", args=[guest_order.data["id"]]),
                {"status": st},
                format="json",
            )
        self.client.force_authenticate(user=None)
        guest_inv_res = self.client.get(
            f"{reverse('public-billing-invoices')}?qr_token={self.table.qr_token}",
            HTTP_X_GUEST_SESSION=guest_token,
        )
        self.assertEqual(guest_inv_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(guest_inv_res.data), 1)

        # Flow B: Registered customer logs in with Mobile OTP -> NO automatic discount just for logging in!
        table_reg = RestaurantTable.objects.create(table_number="T-32", capacity=4)
        reg_guest_token = self.client.get(
            reverse("public-table-resolve", args=[table_reg.qr_token])
        ).data["guest_session_token"]
        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9844455566", "qr_token": table_reg.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=reg_guest_token,
            )
            otp_code = mock_send.call_args.args[1]
        reg_verify = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9844455566",
                "otp": otp_code,
                "full_name": "Neha Sharma",
                "qr_token": table_reg.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=reg_guest_token,
        )
        self.assertEqual(reg_verify.status_code, status.HTTP_200_OK)
        reg_loyalty_token = reg_verify.data["loyalty_session_token"]

        # Cart = ₹400 (< ₹600 min_order_amount) -> NO discount granted just for logging in!
        below_min_order = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": table_reg.qr_token,
                "client_request_id": "reg-below-min",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=reg_guest_token,
            HTTP_X_LOYALTY_SESSION=reg_loyalty_token,
        )
        self.assertEqual(below_min_order.status_code, status.HTTP_201_CREATED)
        self.assertEqual(below_min_order.data["discount_amount"], "0.00")

        # Cart = ₹800 (>= ₹600 min_order_amount) -> configured offer applies cleanly!
        meets_min_order = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": table_reg.qr_token,
                "client_request_id": "reg-meets-min",
                "items": [{"menu_item_id": self.item.id, "quantity": 2}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=reg_guest_token,
            HTTP_X_LOYALTY_SESSION=reg_loyalty_token,
        )
        self.assertEqual(meets_min_order.status_code, status.HTTP_201_CREATED)
        self.assertEqual(meets_min_order.data["discount_amount"], "100.00")
        self.assertEqual(meets_min_order.data["net_amount"], "700.00")

        # Registered customer invoices CANNOT be read without X-Loyalty-Session!
        inv_blocked = self.client.get(
            f"{reverse('public-billing-invoices')}?qr_token={table_reg.qr_token}",
            HTTP_X_GUEST_SESSION=reg_guest_token,
        )
        self.assertEqual(inv_blocked.status_code, status.HTTP_401_UNAUTHORIZED)






