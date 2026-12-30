"""Django Admin configuration for Category and MenuItem."""

from django.contrib import admin

from .models import Category, MenuItem


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "display_order", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "price",
        "food_type",
        "is_available",
        "is_active",
        "preparation_time",
        "display_order",
    )
    list_filter = ("category", "food_type", "is_available", "is_active")
    search_fields = ("name", "description")
