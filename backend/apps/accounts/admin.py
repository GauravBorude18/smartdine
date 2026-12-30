"""Django Admin registration for SmartDine User."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "full_name", "email", "role", "is_active", "created_at")
    list_filter = ("role", "is_active")
    search_fields = ("username", "full_name", "email", "phone")
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("SmartDine Role & Profile", {"fields": ("full_name", "role", "phone")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("SmartDine Role & Profile", {"fields": ("email", "full_name", "role", "phone")}),
    )
