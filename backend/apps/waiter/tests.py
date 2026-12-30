"""Comprehensive tests for Waiter Service Management, Permissions, Cleaning Gates, and WebSockets."""

from decimal import Decimal

from asgiref.sync import async_to_sync
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.billing.models import Invoice, Payment, RestaurantSetting
from apps.menu.models import Category, MenuItem
from apps.orders.models import Order
from apps.realtime.routing import websocket_urlpatterns
from apps.tables.models import GuestSession, RestaurantTable

from .models import Complaint, CustomerServiceRequest, PaymentInquiry, StaffAuditLog, TableCleaningLog

User = get_user_model()


class WaiterWorkflowAndSecurityTests(APITestCase):
    """End-to-end tests for Waiter dashboard, serving, support, payment checks, escalation, and cleaning."""

    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user(
            username="w_admin",
            email="w_admin@smartdine.local",
            password="AdminUser!2026",
            full_name="Head Admin",
            role=User.Role.ADMIN,
        )
        self.kitchen = User.objects.create_user(
            username="w_chef",
            email="w_chef@smartdine.local",
            password="KitchenUser!2026",
            full_name="Executive Chef",
            role=User.Role.KITCHEN,
        )
        self.waiter_a = User.objects.create_user(
            username="waiter_a",
            email="waiter_a@smartdine.local",
            password="WaiterUser!2026",
            full_name="Arjun Waiter",
            role=User.Role.WAITER,
        )
        self.waiter_b = User.objects.create_user(
            username="waiter_b",
            email="waiter_b@smartdine.local",
            password="WaiterUser!2026",
            full_name="Meera Waiter",
            role=User.Role.WAITER,
        )

        self.setting = RestaurantSetting.objects.create(
            restaurant_name="SmartDine",
            default_cgst_rate=Decimal("2.50"),
            default_sgst_rate=Decimal("2.50"),
            gst_enabled=True,
        )

        self.table_1 = RestaurantTable.objects.create(
            table_number="WT-01",
            capacity=4,
            assigned_waiter=self.waiter_a,
        )
        self.table_2 = RestaurantTable.objects.create(
            table_number="WT-02",
            capacity=2,
            assigned_waiter=self.waiter_b,
        )

        self.category = Category.objects.create(name="Mains", display_order=1)
        self.item = MenuItem.objects.create(
            category=self.category,
            name="Paneer Handi",
            price=Decimal("300.00"),
            is_taxable=True,
            is_available=True,
        )

    def _auth_as(self, user):
        self.client.force_authenticate(user=user)

    def _create_guest_session(self, table: RestaurantTable) -> str:
        res = self.client.get(f"/api/v1/public/tables/{table.qr_token}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        return res.data["guest_session_token"]

    def _place_guest_order(self, table: RestaurantTable, guest_token: str, customer_name: str = "Rohan Guest") -> dict:
        self.client.force_authenticate(user=None)
        res = self.client.post(
            "/api/v1/public/orders/",
            {
                "qr_token": table.qr_token,
                "continue_as_guest": True,
                "customer_name": customer_name,
                "payment_mode": "AFTER_MEAL",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            HTTP_X_GUEST_SESSION=guest_token,
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        return res.data

    def test_full_waiter_lifecycle_serving_payment_escalation_cleaning_and_release(self):
        # 1. Guest scans WT-01, places order, and requests water
        guest_token = self._create_guest_session(self.table_1)
        order_data = self._place_guest_order(self.table_1, guest_token)
        order_id = order_data["id"]

        req_res = self.client.post(
            "/api/v1/public/service-requests/",
            {
                "qr_token": self.table_1.qr_token,
                "order_id": order_id,
                "request_type": "WATER",
                "message": "Please bring 2 glasses of warm water.",
                "customer_name": "Rohan Guest",
            },
            HTTP_X_GUEST_SESSION=guest_token,
            format="json",
        )
        self.assertEqual(req_res.status_code, status.HTTP_201_CREATED)
        req_id = req_res.data["id"]

        # 2. Kitchen takes order through ACCEPTED -> PREPARING -> READY
        self._auth_as(self.kitchen)
        for next_status in ("ACCEPTED", "PREPARING", "READY"):
            st_res = self.client.patch(
                f"/api/v1/kitchen/orders/{order_id}/status/",
                {"status": next_status},
                format="json",
            )
            self.assertEqual(st_res.status_code, status.HTTP_200_OK)

        # 3. Assigned Waiter sees order READY & Water request on dashboard
        self._auth_as(self.waiter_a)
        dash_res = self.client.get("/api/v1/waiter/dashboard/")
        self.assertEqual(dash_res.status_code, status.HTTP_200_OK)
        self.assertEqual(dash_res.data["summary"]["ready_to_serve"], 1)
        self.assertEqual(dash_res.data["summary"]["open_requests"], 1)
        self.assertEqual([t["table_number"] for t in dash_res.data["tables"]], ["WT-01"])

        # Waiter marks order SERVED -> served_by + served_at saved; table NOT released yet!
        serve_res = self.client.post(f"/api/v1/waiter/orders/{order_id}/serve/", format="json")
        self.assertEqual(serve_res.status_code, status.HTTP_200_OK)
        self.assertEqual(serve_res.data["order"]["status"], "SERVED")
        self.assertEqual(serve_res.data["order"]["served_by_name"], "Arjun Waiter")
        self.assertIsNotNone(serve_res.data["order"]["served_at"])

        self.table_1.refresh_from_db()
        self.assertNotEqual(self.table_1.status, RestaurantTable.Status.AVAILABLE)

        # Verify Customer & Admin both see SERVED and served_by_name
        order_obj = Order.objects.get(pk=order_id)
        self.assertEqual(order_obj.served_by_id, self.waiter_a.id)
        self.assertIsNotNone(order_obj.served_at)

        # 4. Waiter resolves customer water request
        resolve_req = self.client.patch(
            f"/api/v1/waiter/service-requests/{req_id}/",
            {"status": "RESOLVED", "resolution_notes": "Warm water delivered."},
            format="json",
        )
        self.assertEqual(resolve_req.status_code, status.HTTP_200_OK)
        self.assertEqual(resolve_req.data["status"], "RESOLVED")

        # 5. Cleaning must be blocked before Admin verifies payment
        clean_blocked = self.client.post(f"/api/v1/waiter/tables/{self.table_1.id}/cleaning/start/", format="json")
        self.assertEqual(clean_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("blockers", clean_blocked.data)

        # 6. Waiter checks payment & sends Cash Ready inquiry to Admin (cannot mark PAID directly)
        invoice = Invoice.objects.get(table=self.table_1)
        self.assertEqual(invoice.payment_status, Invoice.PaymentStatus.PENDING)

        inq_res = self.client.post(
            "/api/v1/waiter/payment-inquiries/",
            {
                "table_id": self.table_1.id,
                "invoice_id": invoice.id,
                "order_id": order_id,
                "customer_response": "CASH_READY",
                "notes": "Customer handed over cash note for verification.",
            },
            format="json",
        )
        self.assertEqual(inq_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(inq_res.data["notified_admin"])
        inquiry_id = inq_res.data["id"]

        # Waiter must be forbidden from Admin payment verification, refund, coupons, billing settings
        cash_attempt = self.client.post(
            f"/api/v1/billing/invoices/{invoice.id}/payments/",
            {
                "amount": str(invoice.grand_total),
                "payment_method": "CASH",
                "transaction_reference": "TRY",
            },
            format="json",
        )
        self.assertEqual(cash_attempt.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post(
                f"/api/v1/billing/invoices/{invoice.id}/refund/",
                {"amount": "10.00"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/v1/billing/settings/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get("/api/v1/admin/discounts/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 7. Waiter raises complaint & escalates to Admin
        cmp_res = self.client.post(
            "/api/v1/waiter/complaints/",
            {
                "table_id": self.table_1.id,
                "order_id": order_id,
                "category": "FOOD_QUALITY",
                "priority": "HIGH",
                "title": "Dish served lukewarm",
                "description": "Customer asked for partial goodwill replacement.",
                "escalate_to_admin": True,
            },
            format="json",
        )
        self.assertEqual(cmp_res.status_code, status.HTTP_201_CREATED)
        complaint_id = cmp_res.data["id"]
        self.assertEqual(cmp_res.data["status"], "ESCALATED")

        # 8. Admin records PARTIAL cash payment -> table still blocked!
        self._auth_as(self.admin)
        ack_res = self.client.patch(f"/api/v1/admin/payment-inquiries/{inquiry_id}/acknowledge/", format="json")
        self.assertEqual(ack_res.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(ack_res.data["admin_reviewed_by"])

        part_cash = self.client.post(
            f"/api/v1/billing/invoices/{invoice.id}/payments/",
            {
                "amount": "100.00",
                "payment_method": "CASH",
                "transaction_reference": "CASH-PARTIAL",
            },
            format="json",
        )
        self.assertEqual(part_cash.status_code, status.HTTP_200_OK)
        invoice.refresh_from_db()
        self.assertEqual(invoice.payment_status, Invoice.PaymentStatus.PARTIALLY_PAID)

        self._auth_as(self.waiter_a)
        partial_clean = self.client.post(f"/api/v1/waiter/tables/{self.table_1.id}/cleaning/start/", format="json")
        self.assertEqual(partial_clean.status_code, status.HTTP_400_BAD_REQUEST)

        # 9. Admin settles remaining payment -> table moves to WAITING_CLEANING (NOT yet AVAILABLE!)
        self._auth_as(self.admin)
        full_cash = self.client.post(
            f"/api/v1/billing/invoices/{invoice.id}/payments/",
            {
                "amount": str(invoice.outstanding_amount),
                "payment_method": "CASH",
                "transaction_reference": "CASH-FINAL",
            },
            format="json",
        )
        self.assertEqual(full_cash.status_code, status.HTTP_200_OK)

        self.table_1.refresh_from_db()
        self.assertEqual(self.table_1.status, RestaurantTable.Status.WAITING_CLEANING)
        self.assertEqual(self.table_1.cleaning_status, RestaurantTable.CleaningStatus.WAITING)

        # Unresolved complaint must STILL block table cleaning/release!
        self._auth_as(self.waiter_a)
        cmp_blocked = self.client.post(f"/api/v1/waiter/tables/{self.table_1.id}/cleaning/start/", format="json")
        self.assertEqual(cmp_blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(any("CMP-" in b for b in cmp_blocked.data["blockers"]))

        # Admin reviews & resolves complaint with instructions
        self._auth_as(self.admin)
        admin_cmp = self.client.patch(
            f"/api/v1/admin/complaints/{complaint_id}/",
            {
                "priority": "CRITICAL",
                "status": "RESOLVED",
                "resolution_action": "REPLACEMENT_APPROVED",
                "admin_instructions": "Dessert offered complimentary.",
            },
            format="json",
        )
        self.assertEqual(admin_cmp.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_cmp.data["status"], "RESOLVED")
        self.assertEqual(admin_cmp.data["resolution_action"], "REPLACEMENT_APPROVED")

        # 10. Waiter starts and completes cleaning -> table becomes AVAILABLE and new guest can scan!
        self._auth_as(self.waiter_a)
        start_clean = self.client.post(
            f"/api/v1/waiter/tables/{self.table_1.id}/cleaning/start/",
            {"notes": "Sanitizing table"},
            format="json",
        )
        self.assertEqual(start_clean.status_code, status.HTTP_200_OK)
        self.table_1.refresh_from_db()
        self.assertEqual(self.table_1.status, RestaurantTable.Status.CLEANING)

        done_clean = self.client.post(
            f"/api/v1/waiter/tables/{self.table_1.id}/cleaning/complete/",
            {"notes": "Table wiped and reset"},
            format="json",
        )
        self.assertEqual(done_clean.status_code, status.HTTP_200_OK)
        self.table_1.refresh_from_db()
        self.assertEqual(self.table_1.status, RestaurantTable.Status.AVAILABLE)
        self.assertEqual(self.table_1.cleaning_status, RestaurantTable.CleaningStatus.COMPLETED)
        self.assertEqual(self.table_1.last_cleaned_by_id, self.waiter_a.id)
        self.assertFalse(GuestSession.objects.filter(table=self.table_1, is_active=True).exists())

        # New guest session works cleanly after table release
        self.client.force_authenticate(user=None)
        new_guest = self._create_guest_session(self.table_1)
        self.assertNotEqual(new_guest, guest_token)

        # Verify Admin overview shows served order, inquiry, complaint, cleaning log, and audit trail
        self._auth_as(self.admin)
        overview = self.client.get("/api/v1/admin/service/overview/")
        self.assertEqual(overview.status_code, status.HTTP_200_OK)
        self.assertEqual(len(overview.data["served_orders"]), 1)
        self.assertEqual(len(overview.data["payment_inquiries"]), 1)
        self.assertEqual(len(overview.data["complaints"]), 1)
        self.assertEqual(overview.data["cleaning_logs"][0]["status"], "COMPLETED")
        self.assertGreaterEqual(StaffAuditLog.objects.count(), 4)

    def test_multi_waiter_strict_isolation_and_unauthorized_role_blocks(self):
        guest_1 = self._create_guest_session(self.table_1)
        order_1 = self._place_guest_order(self.table_1, guest_1)

        self._auth_as(self.kitchen)
        self.client.patch(f"/api/v1/kitchen/orders/{order_1['id']}/status/", {"status": "ACCEPTED"}, format="json")
        self.client.patch(f"/api/v1/kitchen/orders/{order_1['id']}/status/", {"status": "PREPARING"}, format="json")
        self.client.patch(f"/api/v1/kitchen/orders/{order_1['id']}/status/", {"status": "READY"}, format="json")

        # Kitchen cannot hit waiter dashboard
        self.assertEqual(self.client.get("/api/v1/waiter/dashboard/").status_code, status.HTTP_403_FORBIDDEN)

        # Waiter B cannot access or mutate Waiter A's WT-01
        self._auth_as(self.waiter_b)
        dash_b = self.client.get("/api/v1/waiter/dashboard/")
        self.assertEqual(dash_b.status_code, status.HTTP_200_OK)
        self.assertEqual([t["table_number"] for t in dash_b.data["tables"]], ["WT-02"])

        self.assertEqual(
            self.client.post(f"/api/v1/waiter/orders/{order_1['id']}/serve/", format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/waiter/service-requests/",
                {"table_id": self.table_1.id, "request_type": "WATER"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/waiter/payment-inquiries/",
                {"table_id": self.table_1.id, "customer_response": "STILL_PENDING"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/waiter/complaints/",
                {
                    "table_id": self.table_1.id,
                    "category": "OTHER",
                    "priority": "LOW",
                    "title": "Cross table test",
                    "description": "Should fail",
                },
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/waiter/tables/{self.table_1.id}/cleaning/start/", format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # Waiter cannot access kitchen queue or admin service overview
        self.assertEqual(self.client.get("/api/v1/kitchen/orders/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/v1/admin/service/overview/").status_code, status.HTTP_403_FORBIDDEN)

    @override_settings(DEBUG=True, OTP_PROVIDER="console")
    def test_payment_failure_and_registered_customer_flow(self):
        guest_2 = self._create_guest_session(self.table_2)

        self.client.force_authenticate(user=None)
        send_otp_res = self.client.post(
            "/api/v1/public/loyalty/send-otp/",
            {"mobile_number": "9876543210"},
            HTTP_X_GUEST_SESSION=guest_2,
            format="json",
        )
        self.assertEqual(send_otp_res.status_code, status.HTTP_200_OK, send_otp_res.data)
        verify_res = self.client.post(
            "/api/v1/public/loyalty/verify-otp/",
            {
                "mobile_number": "9876543210",
                "otp": send_otp_res.data["dev_otp"],
                "full_name": "Priya Sharma",
            },
            HTTP_X_GUEST_SESSION=guest_2,
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK, verify_res.data)
        loyalty_token = verify_res.data["loyalty_session_token"]

        ord_res = self.client.post(
            "/api/v1/public/orders/",
            {
                "qr_token": self.table_2.qr_token,
                "customer_name": "Priya Sharma",
                "payment_mode": "AFTER_MEAL",
                "items": [{"menu_item_id": self.item.id, "quantity": 1}],
            },
            HTTP_X_GUEST_SESSION=guest_2,
            HTTP_X_LOYALTY_SESSION=loyalty_token,
            format="json",
        )
        self.assertEqual(ord_res.status_code, status.HTTP_201_CREATED)
        order_id = ord_res.data["id"]

        self._auth_as(self.kitchen)
        for st in ("ACCEPTED", "PREPARING", "READY"):
            self.client.patch(f"/api/v1/kitchen/orders/{order_id}/status/", {"status": st}, format="json")

        self._auth_as(self.waiter_b)
        self.client.post(f"/api/v1/waiter/orders/{order_id}/serve/", format="json")

        invoice = Invoice.objects.get(table=self.table_2)
        # Simulate failed gateway payment
        Payment.objects.create(
            invoice=invoice,
            payment_method=Payment.Method.RAZORPAY,
            payment_mode=Order.PaymentMode.AFTER_MEAL,
            amount=invoice.grand_total,
            status=Payment.Status.FAILED,
            remarks="Insufficient funds",
        )
        invoice.payment_status = Invoice.PaymentStatus.FAILED
        invoice.save(update_fields=["payment_status"])

        inq = self.client.post(
            "/api/v1/waiter/payment-inquiries/",
            {
                "table_id": self.table_2.id,
                "invoice_id": invoice.id,
                "customer_response": "ISSUE",
                "notes": "Razorpay payment failed for customer.",
            },
            format="json",
        )
        self.assertEqual(inq.status_code, status.HTTP_201_CREATED)
        self.assertIn("FAILED", inq.data["gateway_status_snapshot"])

        # Table cannot be cleaned while payment is FAILED
        self.assertEqual(
            self.client.post(f"/api/v1/waiter/tables/{self.table_2.id}/cleaning/start/", format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_realtime_websocket_notifications_and_auth_guards(self):
        guest_1 = self._create_guest_session(self.table_1)
        order_1 = self._place_guest_order(self.table_1, guest_1)

        token_waiter_a = str(RefreshToken.for_user(self.waiter_a).access_token)
        token_waiter_b = str(RefreshToken.for_user(self.waiter_b).access_token)
        token_admin = str(RefreshToken.for_user(self.admin).access_token)

        async def _run_ws_flow():
            app = URLRouter(websocket_urlpatterns)

            # Unauthenticated staff socket rejected
            bad_staff = WebsocketCommunicator(app, "/ws/staff/?token=invalid-token")
            connected, close_code = await bad_staff.connect()
            self.assertFalse(connected)
            self.assertEqual(close_code, 4001)

            # Invalid guest socket rejected
            bad_cust = WebsocketCommunicator(
                app, f"/ws/customer/{self.table_1.qr_token}/?guest_session=wrong-token"
            )
            c_ok, c_code = await bad_cust.connect()
            self.assertFalse(c_ok)
            self.assertEqual(c_code, 4003)

            # Valid connections for Waiter A, Waiter B, Admin, Customer
            comm_wa = WebsocketCommunicator(app, f"/ws/staff/?token={token_waiter_a}")
            comm_wb = WebsocketCommunicator(app, f"/ws/staff/?token={token_waiter_b}")
            comm_adm = WebsocketCommunicator(app, f"/ws/staff/?token={token_admin}")
            comm_cust = WebsocketCommunicator(
                app, f"/ws/customer/{self.table_1.qr_token}/?guest_session={guest_1}"
            )

            for c in (comm_wa, comm_wb, comm_adm, comm_cust):
                ok, _ = await c.connect()
                self.assertTrue(ok)
            for c in (comm_wa, comm_wb, comm_adm):
                welcome = await c.receive_json_from()
                self.assertEqual(welcome["event"], "CONNECTED")

            return app, comm_wa, comm_wb, comm_adm, comm_cust

        # Connect, advance order to READY in sync test thread, then verify socket receipt
        async def _full_ws_test():
            from asgiref.sync import sync_to_async
            from apps.orders.services import transition_kitchen_order_status

            _, comm_wa, comm_wb, comm_adm, comm_cust = await _run_ws_flow()

            await sync_to_async(transition_kitchen_order_status)(
                order_id=order_1["id"], target_status=Order.Status.ACCEPTED, staff_user=self.kitchen
            )
            await sync_to_async(transition_kitchen_order_status)(
                order_id=order_1["id"], target_status=Order.Status.PREPARING, staff_user=self.kitchen
            )
            await sync_to_async(transition_kitchen_order_status)(
                order_id=order_1["id"], target_status=Order.Status.READY, staff_user=self.kitchen
            )

            # Drain ACCEPTED and PREPARING messages first
            for expected in ("ORDER_ACCEPTED", "ORDER_PREPARING", "ORDER_READY"):
                m_wa = await comm_wa.receive_json_from()
                m_adm = await comm_adm.receive_json_from()
                m_cust = await comm_cust.receive_json_from()
                self.assertEqual(m_wa["event"], expected)
                self.assertEqual(m_adm["event"], expected)
                self.assertEqual(m_cust["event"], expected)

            self.assertTrue(await comm_wb.receive_nothing())
            for c in (comm_wa, comm_wb, comm_adm, comm_cust):
                await c.disconnect()

        async_to_sync(_full_ws_test)()
