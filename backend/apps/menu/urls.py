"""URL routes for categories and menu items."""

from django.urls import path

from .views import (
    CategoryDetailView,
    CategoryListCreateView,
    MenuItemAvailabilityView,
    MenuItemDetailView,
    MenuItemListCreateView,
)

urlpatterns = [
    path("menu/categories/", CategoryListCreateView.as_view(), name="category-list-create"),
    path("menu/categories/<int:pk>/", CategoryDetailView.as_view(), name="category-detail"),
    path("menu/items/", MenuItemListCreateView.as_view(), name="menuitem-list-create"),
    path("menu/items/<int:pk>/", MenuItemDetailView.as_view(), name="menuitem-detail"),
    path(
        "menu/items/<int:pk>/availability/",
        MenuItemAvailabilityView.as_view(),
        name="menuitem-availability",
    ),
]
