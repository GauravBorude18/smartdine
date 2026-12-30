"""WebSocket URL routing for SmartDine real-time notifications."""

from django.urls import path

from .consumers import CustomerTableConsumer, StaffNotificationConsumer

websocket_urlpatterns = [
    path("ws/staff/", StaffNotificationConsumer.as_asgi()),
    path("ws/customer/<str:qr_token>/", CustomerTableConsumer.as_asgi()),
]
