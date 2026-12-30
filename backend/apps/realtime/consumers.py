"""Authenticated WebSocket consumers for Staff (Admin, Waiter, Kitchen) and Customer table sessions."""

import json
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.tables.models import GuestSession, RestaurantTable

User = get_user_model()


@database_sync_to_async
def _authenticate_staff_token(raw_token: str):
    if not raw_token:
        return None
    try:
        validated = AccessToken(raw_token)
        user_id = validated.get("user_id")
        if not user_id:
            return None
        user = User.objects.filter(pk=user_id, is_active=True).first()
        if not user or user.role not in (User.Role.ADMIN, User.Role.WAITER, User.Role.KITCHEN):
            return None
        return user
    except Exception:
        return None


@database_sync_to_async
def _authenticate_customer_session(qr_token: str, guest_token: str):
    if not qr_token or not guest_token:
        return None
    table = RestaurantTable.objects.filter(qr_token=qr_token, is_active=True).first()
    if not table or table.status == RestaurantTable.Status.INACTIVE:
        return None
    session = GuestSession.objects.filter(
        table=table,
        session_token=guest_token,
        is_active=True,
        expires_at__gt=timezone.now(),
    ).first()
    if not session:
        return None
    return table.id


class StaffNotificationConsumer(AsyncWebsocketConsumer):
    """WebSocket stream for authenticated Admin, Waiter, and Kitchen Staff."""

    async def connect(self):
        query_params = parse_qs((self.scope.get("query_string") or b"").decode("utf-8"))
        token = (query_params.get("token") or [""])[0].strip()
        user = await _authenticate_staff_token(token)
        if not user:
            await self.close(code=4001)
            return

        self.user = user
        self.groups_joined = [f"role_{user.role.lower()}"]
        if user.role == User.Role.WAITER:
            self.groups_joined.append(f"waiter_{user.id}")

        for grp in self.groups_joined:
            await self.channel_layer.group_add(grp, self.channel_name)

        await self.accept()
        await self.send(
            text_data=json.dumps(
                {
                    "event": "CONNECTED",
                    "role": user.role,
                    "user_id": user.id,
                    "message": f"Connected as {user.role}",
                }
            )
        )

    async def disconnect(self, close_code):
        for grp in getattr(self, "groups_joined", []):
            await self.channel_layer.group_discard(grp, self.channel_name)

    async def smartdine_event(self, event):
        await self.send(text_data=json.dumps(event["payload"]))


class CustomerTableConsumer(AsyncWebsocketConsumer):
    """WebSocket stream scoped strictly to an active Customer table QR + GuestSession."""

    async def connect(self):
        qr_token = self.scope["url_route"]["kwargs"].get("qr_token", "")
        query_params = parse_qs((self.scope.get("query_string") or b"").decode("utf-8"))
        guest_session = (query_params.get("guest_session") or [""])[0].strip()

        table_id = await _authenticate_customer_session(qr_token, guest_session)
        if not table_id:
            await self.close(code=4003)
            return

        self.group_name = f"table_{table_id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if getattr(self, "group_name", None):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def smartdine_event(self, event):
        await self.send(text_data=json.dumps(event["payload"]))
