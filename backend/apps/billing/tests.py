"""Comprehensive tests for Phase 7 Billing, GST, Payments, Razorpay, and Unpaid Reminders."""

import hashlib
import hmac
import json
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

from apps.loyalty.models import Customer, Discount
from apps.menu.models import Category, MenuItem
from apps.orders.models import Order
from apps.tables.models import GuestSession, RestaurantTable

from .models import Invoice, Payment, PaymentAuditLog, PaymentReminder, RestaurantSetting
from .reminder_service import evaluate_and_create_due_reminders

User = get_user_model()


class BillingGSTPaymentTests(APITestCase):
    """Verify GST billing, consolidation, ORDER_TIME deduction, Razorpay, cash, and reminders."""

    def setUp(self):
        cache.clear()
        self.admin_user = User.objects.create_user(
            username="bill_admin",
            email="bill_admin@smartdine.local",
            password="AdminUser!2026",
            full_name="Billing Admin",
            role=User.Role.ADMIN,
        )
        self.kitchen_user = User.objects.create_user(
            username="bill_chef",
            email="bill_chef@smartdine.local",
            password="KitchenUser!2026",
            full_name="Kitchen Chef",
            role=User.Role.KITCHEN,
        )
        self.setting = RestaurantSetting.objects.create(
            restaurant_name="SmartDine Bistro",
            gstin="27AABCU9603R1ZM",
            default_cgst_rate=Decimal("2.50"),
            default_sgst_rate=Decimal("2.50"),
            gst_enabled=True,
        )
        self.table = RestaurantTable.objects.create(table_number="T-20", capacity=4)
        self.other_table = RestaurantTable.objects.create(table_number="T-21", capacity=2)

        self.cat = Category.objects.create(name="Specials", display_order=1)
        self.dish_standard = MenuItem.objects.create(
            category=self.cat,
            name="Dal Tadka",
            price=Decimal("200.00"),
            is_taxable=True,
            is_available=True,
        )
        self.dish_custom_gst = MenuItem.objects.create(
            category=self.cat,
            name="Craft Mocktail",
            price=Decimal("100.00"),
            is_taxable=True,
            gst_rate=Decimal("18.00"),
            is_available=True,
        )
        self.dish_exempt = MenuItem.objects.create(
            category=self.cat,
            name="Mineral Water (Exempt)",
            price=Decimal("50.00"),
            is_taxable=False,
            is_available=True,
        )

        # Resolve Table T-20 guest + loyalty session
        t_resp = self.client.get(reverse("public-table-resolve", args=[self.table.qr_token]))
        self.guest_token = t_resp.data["guest_session_token"]

        t2_resp = self.client.get(reverse("public-table-resolve", args=[self.other_table.qr_token]))
        self.other_guest_token = t2_resp.data["guest_session_token"]

        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9820011223", "qr_token": self.table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
            )
            otp = mock_send.call_args.args[1]

        verify = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9820011223",
                "otp": otp,
                "full_name": "Kavita Rao",
                "qr_token": self.table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
        )
        self.loyalty_token = verify.data["loyalty_session_token"]

        with patch("apps.loyalty.sms_providers.ConsoleOTPProvider.send_otp") as mock_send_2:
            self.client.post(
                reverse("public-loyalty-send-otp"),
                {"mobile_number": "9820099887", "qr_token": self.other_table.qr_token},
                format="json",
                HTTP_X_GUEST_SESSION=self.other_guest_token,
            )
            otp_2 = mock_send_2.call_args.args[1]
        verify_2 = self.client.post(
            reverse("public-loyalty-verify-otp"),
            {
                "mobile_number": "9820099887",
                "otp": otp_2,
                "full_name": "Other Diner",
                "qr_token": self.other_table.qr_token,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.other_guest_token,
        )
        self.other_loyalty_token = verify_2.data["loyalty_session_token"]

    def _serve_order(self, order_id: int):
        self.client.force_authenticate(user=self.kitchen_user)
        for st in (
            Order.Status.ACCEPTED,
            Order.Status.PREPARING,
            Order.Status.READY,
            Order.Status.SERVED,
        ):
            r = self.client.patch(
                reverse("kitchen-order-status", args=[order_id]),
                {"status": st},
                format="json",
            )
            self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.client.force_authenticate(user=None)

    def test_single_consolidated_gst_discount_partial_full_cash_and_pdf_generation(self):
        # Active 10% first-order discount
        now = timezone.now()
        Discount.objects.create(
            name="First Visit 10%",
            rule_type=Discount.RuleType.FIRST_ORDER,
            discount_type=Discount.DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            min_order_amount=Decimal("100.00"),
            min_completed_orders=0,
            max_completed_orders=0,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=5),
            is_active=True,
        )

        # Place Order 1: 1x Dal Tadka (200 @ 5% GST) + 1x Mineral Water (50 @ 0% tax) = 250 subtotal
        o1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "bill-o1",
                "items": [
                    {"menu_item_id": self.dish_standard.id, "quantity": 1},
                    {"menu_item_id": self.dish_exempt.id, "quantity": 1},
                ],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(o1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(o1.data["discount_amount"], "25.00")

        # Mark Order 1 SERVED -> auto-creates OPEN PENDING invoice (never auto-PAID!)
        self._serve_order(o1.data["id"])
        order_1_obj = Order.objects.get(pk=o1.data["id"])
        self.assertIsNotNone(order_1_obj.invoice)
        inv = order_1_obj.invoice
        self.assertEqual(inv.payment_status, Invoice.PaymentStatus.PENDING)
        self.assertEqual(inv.bill_status, Invoice.BillStatus.OPEN)
        # Taxable = 250 - 25 = 225.00; only Dal Tadka (180 taxable) incurs 5% GST = 9.00 (4.50 + 4.50)
        self.assertEqual(inv.taxable_amount, Decimal("225.00"))
        self.assertEqual(inv.cgst_amount, Decimal("4.50"))
        self.assertEqual(inv.sgst_amount, Decimal("4.50"))
        self.assertEqual(inv.grand_total, Decimal("234.00"))
        self.assertEqual(inv.outstanding_amount, Decimal("234.00"))

        # Place Order 2 (AFTER_MEAL consolidation): 1x Craft Mocktail (100 @ 18% GST)
        o2 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "bill-o2",
                "items": [{"menu_item_id": self.dish_custom_gst.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self._serve_order(o2.data["id"])
        inv.refresh_from_db()
        self.assertEqual(inv.invoice_type, Invoice.InvoiceType.CONSOLIDATED_TABLE)
        self.assertEqual(len(inv.order_numbers_snapshot), 2)
        # Subtotal 350 - discount 25 = taxable 325.00; prevents duplicate invoices on repeat call
        self.assertEqual(inv.taxable_amount, Decimal("325.00"))
        self.assertEqual(Invoice.objects.filter(table=self.table).count(), 1)

        # Duplicate consolidation call returns same invoice idempotently
        self.client.force_authenticate(user=self.admin_user)
        dup_inv = self.client.post(
            reverse("billing-invoice-list-create"),
            {"order_ids": [o1.data["id"], o2.data["id"]]},
            format="json",
        )
        self.assertEqual(dup_inv.data["id"], inv.id)

        # Partial Cash payment by Admin -> PARTIALLY_PAID, OPEN
        part_resp = self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": "150.00", "payment_method": "CASH", "remarks": "First installment"},
            format="json",
        )
        self.assertEqual(part_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(part_resp.data["payment_status"], "PARTIALLY_PAID")
        self.assertEqual(part_resp.data["bill_status"], "OPEN")
        expected_due = inv.grand_total - Decimal("150.00")
        self.assertEqual(Decimal(part_resp.data["outstanding_amount"]), expected_due)

        # Full remaining Cash payment -> PAID & COMPLETED, Kitchen status stays SERVED
        full_resp = self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": str(expected_due), "payment_method": "CASH", "remarks": "Settled"},
            format="json",
        )
        self.assertEqual(full_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(full_resp.data["payment_status"], "PAID")
        self.assertEqual(full_resp.data["bill_status"], "COMPLETED")
        self.assertEqual(Decimal(full_resp.data["outstanding_amount"]), Decimal("0.00"))
        self.assertEqual(Order.objects.get(pk=o1.data["id"]).status, Order.Status.SERVED)

        # ReportLab PDFs (A4 & 80mm thermal)
        a4_pdf = self.client.get(reverse("billing-invoice-pdf", args=[inv.id]) + "?format=a4")
        self.assertEqual(a4_pdf.status_code, status.HTTP_200_OK)
        self.assertEqual(a4_pdf["Content-Type"], "application/pdf")
        self.assertTrue(a4_pdf.content.startswith(b"%PDF"))

        thermal_pdf = self.client.get(reverse("billing-invoice-pdf", args=[inv.id]) + "?format=thermal")
        self.assertEqual(thermal_pdf.status_code, status.HTTP_200_OK)
        self.assertTrue(thermal_pdf.content.startswith(b"%PDF"))

    @override_settings(
        RAZORPAY_KEY_ID="rzp_test_key",
        RAZORPAY_KEY_SECRET="rzp_test_secret",
        RAZORPAY_WEBHOOK_SECRET="whsec_test_secret",
    )
    def test_order_time_payment_deduction_razorpay_hmac_webhooks_and_permissions(self):
        # ORDER_TIME order
        o1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "ord-time-1",
                "payment_mode": "ORDER_TIME",
                "items": [{"menu_item_id": self.dish_standard.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        oid_1 = o1.data["id"]

        # Unauthorized access from another table blocked
        unauth_gw = self.client.post(
            reverse("public-razorpay-create-order"),
            {"order_id": oid_1},
            format="json",
            HTTP_X_GUEST_SESSION=self.other_guest_token,
            HTTP_X_LOYALTY_SESSION=self.other_loyalty_token,
        )
        self.assertEqual(unauth_gw.status_code, status.HTTP_403_FORBIDDEN)

        # Kitchen cannot record cash payments or access Admin billing
        self.client.force_authenticate(user=self.kitchen_user)
        self.assertEqual(
            self.client.get(reverse("billing-invoice-list-create")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=None)

        # Create Razorpay order with mocked Razorpay HTTP API
        mock_resp = Mock(status_code=200)
        mock_resp.json.return_value = {"id": "order_RzpTest001"}
        with patch("apps.billing.services.requests.post", return_value=mock_resp):
            gw_res = self.client.post(
                reverse("public-razorpay-create-order"),
                {"order_id": oid_1},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
                HTTP_X_LOYALTY_SESSION=self.loyalty_token,
            )
        self.assertEqual(gw_res.status_code, status.HTTP_200_OK)
        self.assertTrue(gw_res.data["gateway_configured"])
        self.assertEqual(gw_res.data["payable_amount"], "210.00")

        # Tampered signature rejected cleanly
        bad_sig = self.client.post(
            reverse("public-razorpay-verify"),
            {
                "razorpay_order_id": "order_RzpTest001",
                "razorpay_payment_id": "pay_Rzp001",
                "razorpay_signature": "tampered_sig",
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(bad_sig.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid HMAC-SHA256 signature succeeds
        valid_sig = hmac.new(
            b"rzp_test_secret",
            b"order_RzpTest001|pay_Rzp001",
            hashlib.sha256,
        ).hexdigest()
        ok_sig = self.client.post(
            reverse("public-razorpay-verify"),
            {
                "razorpay_order_id": "order_RzpTest001",
                "razorpay_payment_id": "pay_Rzp001",
                "razorpay_signature": valid_sig,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(ok_sig.status_code, status.HTTP_200_OK)

        # Place Order 2 (AFTER_MEAL) and serve it first -> opens table-visit invoice (210.00 PENDING)
        # Then serve Order 1 (ORDER_TIME prepaid 210.00) -> consolidates onto OPEN invoice and auto-deducts 210.00!
        o2 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "ord-after-2",
                "payment_mode": "AFTER_MEAL",
                "items": [{"menu_item_id": self.dish_standard.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self._serve_order(o2.data["id"])
        self._serve_order(oid_1)

        inv = Order.objects.get(pk=oid_1).invoice
        self.assertEqual(inv.grand_total, Decimal("420.00"))
        self.assertEqual(inv.paid_amount, Decimal("210.00"))
        self.assertEqual(inv.outstanding_amount, Decimal("210.00"))
        self.assertEqual(inv.payment_status, Invoice.PaymentStatus.PARTIALLY_PAID)

        # Customer creates Razorpay order for remaining 210.00 and webhook settles idempotently
        mock_resp_2 = Mock(status_code=200)
        mock_resp_2.json.return_value = {"id": "order_RzpTest002"}
        with patch("apps.billing.services.requests.post", return_value=mock_resp_2):
            self.client.post(
                reverse("public-razorpay-create-order"),
                {"invoice_id": inv.id},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
                HTTP_X_LOYALTY_SESSION=self.loyalty_token,
            )

        webhook_body = json.dumps(
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {"id": "pay_Rzp002", "order_id": "order_RzpTest002"}
                    }
                },
            }
        ).encode("utf-8")
        wh_sig = hmac.new(b"whsec_test_secret", webhook_body, hashlib.sha256).hexdigest()

        wh1 = self.client.post(
            reverse("billing-razorpay-webhook"),
            data=webhook_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=wh_sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_unique_001",
        )
        self.assertEqual(wh1.status_code, status.HTTP_200_OK)
        self.assertEqual(wh1.data["status"], "processed")

        # Duplicate webhook with same event_id must be ignored without double credit
        wh2 = self.client.post(
            reverse("billing-razorpay-webhook"),
            data=webhook_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=wh_sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_unique_001",
        )
        self.assertEqual(wh2.status_code, status.HTTP_200_OK)
        self.assertEqual(wh2.data["status"], "duplicate_ignored")

        inv.refresh_from_db()
        self.assertEqual(inv.payment_status, Invoice.PaymentStatus.PAID)
        self.assertEqual(inv.outstanding_amount, Decimal("0.00"))
        self.assertEqual(inv.paid_amount, Decimal("420.00"))

    def test_placeholder_mode_session_expiry_persistence_and_reminder_schedule(self):
        # Create and serve an unpaid order with unconfigured Razorpay placeholder mode
        o1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "unpaid-rem-1",
                "items": [{"menu_item_id": self.dish_standard.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self._serve_order(o1.data["id"])
        inv = Order.objects.get(pk=o1.data["id"]).invoice

        # Placeholder mode returns safe TEST_PLACEHOLDER notice without marking PAID
        gw_placeholder = self.client.post(
            reverse("public-razorpay-create-order"),
            {"invoice_id": inv.id},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(gw_placeholder.status_code, status.HTTP_200_OK)
        self.assertFalse(gw_placeholder.data["gateway_configured"])
        inv.refresh_from_db()
        self.assertEqual(inv.payment_status, Invoice.PaymentStatus.PENDING)

        # Simulate guest session expiry & table reuse -> outstanding balance MUST persist for Admin
        GuestSession.objects.filter(session_token=self.guest_token).update(
            is_active=False,
            expires_at=timezone.now() - timedelta(hours=1),
        )
        inv.refresh_from_db()
        self.assertEqual(inv.outstanding_amount, Decimal("210.00"))

        # Test reminder schedule: 20m (0), 35m (Stage 1), duplicate check (0), 65m (Stage 2), 125m (Stage 3)
        served_base = timezone.now() - timedelta(minutes=20)
        inv.served_at = served_base
        inv.save(update_fields=["served_at"])
        self.assertEqual(len(evaluate_and_create_due_reminders()), 0)

        inv.served_at = timezone.now() - timedelta(minutes=35)
        inv.save(update_fields=["served_at"])
        self.assertEqual(len(evaluate_and_create_due_reminders()), 1)
        self.assertEqual(len(evaluate_and_create_due_reminders()), 0)  # no duplicate!

        # Partial payment leaves balance > 0 -> 1h reminder must STILL trigger
        self.client.force_authenticate(user=self.admin_user)
        self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": "100.00", "payment_method": "CASH"},
            format="json",
        )
        inv.served_at = timezone.now() - timedelta(minutes=65)
        inv.save(update_fields=["served_at"])
        stage_2 = evaluate_and_create_due_reminders()
        self.assertEqual(len(stage_2), 1)
        self.assertEqual(stage_2[0].reminder_stage, 2)

        # Full payment settles remaining 110.00 -> next hourly tick triggers ZERO reminders!
        self.client.post(
            reverse("billing-record-payment", args=[inv.id]),
            {"amount": "110.00", "payment_method": "CASH"},
            format="json",
        )
        inv.served_at = timezone.now() - timedelta(minutes=130)
        inv.save(update_fields=["served_at"])
        self.assertEqual(len(evaluate_and_create_due_reminders()), 0)
        self.assertEqual(PaymentReminder.objects.filter(invoice=inv).count(), 2)

    @override_settings(
        RAZORPAY_KEY_ID="rzp_test_key",
        RAZORPAY_KEY_SECRET="rzp_test_secret",
        RAZORPAY_WEBHOOK_SECRET="whsec_test_secret",
    )
    def test_razorpay_full_payment_table_release_and_failure_partial_duplicate_scenarios(self):
        """Test full payment table release, failed/partial preservation, duplicate callbacks, and SERVED-only consolidation."""
        # 1) Place Order 1 (SERVED) + Order 2 (stays PENDING initially) on same guest session
        o1 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "rel-o1",
                "items": [{"menu_item_id": self.dish_standard.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(o1.status_code, status.HTTP_201_CREATED)

        # While order is active, Admin Table API shows OCCUPIED + active_customer_name
        self.client.force_authenticate(user=self.admin_user)
        t_occupied = self.client.get(reverse("table-detail", args=[self.table.id]))
        self.assertEqual(t_occupied.data["status"], RestaurantTable.Status.OCCUPIED)
        self.assertEqual(t_occupied.data["active_customer_name"], "Kavita Rao")
        self.client.force_authenticate(user=None)

        # Try consolidating while Order 1 is still PENDING -> rejected (SERVED-only rule)
        pre_consolidate = self.client.post(
            reverse("public-billing-invoices"),
            {},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(pre_consolidate.status_code, status.HTTP_400_BAD_REQUEST)

        # Serve Order 1 -> invoice created (210.00), then place Order 2 (PENDING -> SERVED)
        self._serve_order(o1.data["id"])
        o2 = self.client.post(
            reverse("public-order-list-create"),
            {
                "qr_token": self.table.qr_token,
                "client_request_id": "rel-o2",
                "items": [{"menu_item_id": self.dish_exempt.id, "quantity": 1}],
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(o2.status_code, status.HTTP_201_CREATED)

        # Customer consolidates while Order 2 is PENDING -> ONLY SERVED Order 1 included (210.00)
        cons_partial = self.client.post(
            reverse("public-billing-invoices"),
            {},
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(cons_partial.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(cons_partial.data["grand_total"]), Decimal("210.00"))

        # Serve Order 2 -> both orders consolidate cleanly onto the SAME invoice (210 + 50 = 260.00)
        self._serve_order(o2.data["id"])
        inv = Order.objects.get(pk=o1.data["id"]).invoice
        self.assertEqual(Order.objects.get(pk=o2.data["id"]).invoice_id, inv.id)
        self.assertEqual(Invoice.objects.filter(table=self.table).count(), 1)
        self.assertEqual(inv.grand_total, Decimal("260.00"))

        # 2) Scenario 2: Failed Razorpay payment (bad signature & payment.failed webhook)
        mock_fail = Mock(status_code=200)
        mock_fail.json.return_value = {"id": "order_Fail001"}
        with patch("apps.billing.services.requests.post", return_value=mock_fail):
            self.client.post(
                reverse("public-razorpay-create-order"),
                {"invoice_id": inv.id},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
                HTTP_X_LOYALTY_SESSION=self.loyalty_token,
            )

        bad_verify = self.client.post(
            reverse("public-razorpay-verify"),
            {
                "razorpay_order_id": "order_Fail001",
                "razorpay_payment_id": "pay_Fail001",
                "razorpay_signature": "bad_sig",
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(bad_verify.status_code, status.HTTP_400_BAD_REQUEST)

        # Also simulate Razorpay payment.failed webhook on a fresh attempt
        mock_fail_wh = Mock(status_code=200)
        mock_fail_wh.json.return_value = {"id": "order_Fail002"}
        with patch("apps.billing.services.requests.post", return_value=mock_fail_wh):
            self.client.post(
                reverse("public-razorpay-create-order"),
                {"invoice_id": inv.id},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
                HTTP_X_LOYALTY_SESSION=self.loyalty_token,
            )
        fail_wh_body = json.dumps(
            {
                "event": "payment.failed",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_Fail002",
                            "order_id": "order_Fail002",
                            "error_description": "Card declined",
                        }
                    }
                },
            }
        ).encode("utf-8")
        fail_wh_sig = hmac.new(b"whsec_test_secret", fail_wh_body, hashlib.sha256).hexdigest()
        wh_fail_resp = self.client.post(
            reverse("billing-razorpay-webhook"),
            data=fail_wh_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=fail_wh_sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_fail_002",
        )
        self.assertEqual(wh_fail_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(
            Payment.objects.get(gateway_order_id="order_Fail002").status,
            Payment.Status.FAILED,
        )

        self.table.refresh_from_db()
        gs = GuestSession.objects.get(session_token=self.guest_token)
        self.assertTrue(gs.is_active)
        self.assertEqual(self.table.status, RestaurantTable.Status.OCCUPIED)

        self.client.force_authenticate(user=self.admin_user)
        t_after_fail = self.client.get(reverse("table-detail", args=[self.table.id]))
        self.assertEqual(t_after_fail.data["active_customer_name"], "Kavita Rao")
        self.client.force_authenticate(user=None)

        # 3) Scenario 3: Partial payment (₹100.00 of ₹260.00) -> table NOT released
        mock_part = Mock(status_code=200)
        mock_part.json.return_value = {"id": "order_Part001"}
        with patch("apps.billing.services.requests.post", return_value=mock_part):
            self.client.post(
                reverse("public-razorpay-create-order"),
                {"invoice_id": inv.id, "amount": "100.00"},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
                HTTP_X_LOYALTY_SESSION=self.loyalty_token,
            )

        part_sig = hmac.new(
            b"rzp_test_secret",
            b"order_Part001|pay_Part001",
            hashlib.sha256,
        ).hexdigest()
        part_ok = self.client.post(
            reverse("public-razorpay-verify"),
            {
                "razorpay_order_id": "order_Part001",
                "razorpay_payment_id": "pay_Part001",
                "razorpay_signature": part_sig,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(part_ok.status_code, status.HTTP_200_OK)

        inv.refresh_from_db()
        self.table.refresh_from_db()
        gs.refresh_from_db()
        self.assertEqual(inv.payment_status, Invoice.PaymentStatus.PARTIALLY_PAID)
        self.assertEqual(inv.bill_status, Invoice.BillStatus.OPEN)
        self.assertEqual(inv.outstanding_amount, Decimal("160.00"))
        self.assertTrue(gs.is_active)
        self.assertEqual(self.table.status, RestaurantTable.Status.OCCUPIED)

        # 4) Scenario 1: Full remaining ₹160.00 Razorpay test payment -> PAID + COMPLETED + table AVAILABLE + name cleared
        mock_full = Mock(status_code=200)
        mock_full.json.return_value = {"id": "order_Full002"}
        with patch("apps.billing.services.requests.post", return_value=mock_full):
            self.client.post(
                reverse("public-razorpay-create-order"),
                {"invoice_id": inv.id},
                format="json",
                HTTP_X_GUEST_SESSION=self.guest_token,
                HTTP_X_LOYALTY_SESSION=self.loyalty_token,
            )

        full_sig = hmac.new(
            b"rzp_test_secret",
            b"order_Full002|pay_Full002",
            hashlib.sha256,
        ).hexdigest()
        full_ok = self.client.post(
            reverse("public-razorpay-verify"),
            {
                "razorpay_order_id": "order_Full002",
                "razorpay_payment_id": "pay_Full002",
                "razorpay_signature": full_sig,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(full_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(full_ok.data["invoice"]["payment_status"], "PAID")
        self.assertEqual(full_ok.data["invoice"]["bill_status"], "COMPLETED")

        inv.refresh_from_db()
        self.table.refresh_from_db()
        gs.refresh_from_db()
        self.assertEqual(inv.payment_status, Invoice.PaymentStatus.PAID)
        self.assertEqual(inv.bill_status, Invoice.BillStatus.COMPLETED)
        self.assertEqual(inv.outstanding_amount, Decimal("0.00"))
        self.assertFalse(gs.is_active)
        self.assertEqual(self.table.status, RestaurantTable.Status.AVAILABLE)

        # Admin active table display no longer shows customer's name
        self.client.force_authenticate(user=self.admin_user)
        t_released = self.client.get(reverse("table-detail", args=[self.table.id]))
        self.assertEqual(t_released.data["status"], RestaurantTable.Status.AVAILABLE)
        self.assertIsNone(t_released.data["active_customer_name"])
        self.client.force_authenticate(user=None)

        # 5) Scenario 4: Duplicate verification callback AND duplicate payment.captured webhook
        dup_callback = self.client.post(
            reverse("public-razorpay-verify"),
            {
                "razorpay_order_id": "order_Full002",
                "razorpay_payment_id": "pay_Full002",
                "razorpay_signature": full_sig,
            },
            format="json",
            HTTP_X_GUEST_SESSION=self.guest_token,
            HTTP_X_LOYALTY_SESSION=self.loyalty_token,
        )
        self.assertEqual(dup_callback.status_code, status.HTTP_200_OK)

        wh_payload = json.dumps(
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {"id": "pay_Full002", "order_id": "order_Full002"}
                    }
                },
            }
        ).encode("utf-8")
        wh_sig = hmac.new(b"whsec_test_secret", wh_payload, hashlib.sha256).hexdigest()
        wh1 = self.client.post(
            reverse("billing-razorpay-webhook"),
            data=wh_payload,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=wh_sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_full_002",
        )
        self.assertEqual(wh1.status_code, status.HTTP_200_OK)
        wh2 = self.client.post(
            reverse("billing-razorpay-webhook"),
            data=wh_payload,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=wh_sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_full_002",
        )
        self.assertEqual(wh2.status_code, status.HTTP_200_OK)
        self.assertEqual(wh2.data["status"], "duplicate_ignored")

        inv.refresh_from_db()
        self.assertEqual(inv.paid_amount, Decimal("260.00"))
        self.assertEqual(Payment.objects.filter(invoice=inv, status=Payment.Status.PAID).count(), 2)

        # 6) Scenario 5: Historical billing, orders, customer, and audit logs remain intact for Admin
        self.client.force_authenticate(user=self.admin_user)
        hist_resp = self.client.get(reverse("billing-invoice-detail", args=[inv.id]))
        self.assertEqual(hist_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(hist_resp.data["customer_name_snapshot"], "Kavita Rao")
        self.assertEqual(len(hist_resp.data["order_numbers_snapshot"]), 2)
        self.assertTrue(
            PaymentAuditLog.objects.filter(invoice=inv, action="TABLE_RELEASED").exists()
        )
        self.assertTrue(Customer.objects.filter(mobile_number="+919820011223").exists())
