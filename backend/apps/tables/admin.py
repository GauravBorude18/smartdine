"""Django Admin configuration for RestaurantTable and GuestSession."""

from django.contrib import admin

from .models import GuestSession, RestaurantTable


@admin.register(RestaurantTable)
class RestaurantTableAdmin(admin.ModelAdmin):
    list_display = ("table_number", "capacity", "status", "is_active", "qr_token", "created_at")
    list_filter = ("status", "is_active")
    search_fields = ("table_number", "qr_token")
    readonly_fields = ("qr_token", "created_at", "updated_at")


@admin.register(GuestSession)
class GuestSessionAdmin(admin.ModelAdmin):
    list_display = ("table", "is_active", "expires_at", "last_seen_at", "created_at")
    list_filter = ("is_active", "table")
    readonly_fields = ("session_token", "created_at", "last_seen_at")
