"""API views for Category and MenuItem CRUD and availability toggling."""

from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole, IsKitchenOrAdmin

from .models import Category, MenuItem
from .serializers import (
    CategorySerializer,
    MenuItemAvailabilitySerializer,
    MenuItemSerializer,
)


class CategoryListCreateView(generics.ListCreateAPIView):
    """List food categories (Kitchen/Admin) or create a new category (Admin)."""

    serializer_class = CategorySerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = Category.objects.all().order_by("display_order", "name")

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsKitchenOrAdmin()]
        return [IsAdminRole()]


class CategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve (Kitchen/Admin) or update/delete a food category (Admin only)."""

    serializer_class = CategorySerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = Category.objects.all()

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsKitchenOrAdmin()]
        return [IsAdminRole()]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            image_ref = instance.image
            self.perform_destroy(instance)
            if image_ref:
                image_ref.delete(save=False)
        except ProtectedError:
            return Response(
                {"detail": "Cannot delete category while menu items are assigned to it."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MenuItemListCreateView(generics.ListCreateAPIView):
    """List menu items with filters (Kitchen/Admin) or create a dish with image (Admin)."""

    serializer_class = MenuItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsKitchenOrAdmin()]
        return [IsAdminRole()]

    def get_queryset(self):
        qs = MenuItem.objects.select_related("category").all()
        category_id = self.request.query_params.get("category")
        search = self.request.query_params.get("search")
        food_type = self.request.query_params.get("food_type")
        is_veg = self.request.query_params.get("is_veg")
        is_available = self.request.query_params.get("is_available")
        is_active = self.request.query_params.get("is_active")

        if category_id:
            qs = qs.filter(category_id=category_id)
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(description__icontains=search))
        if food_type in (MenuItem.FoodType.VEG, MenuItem.FoodType.NON_VEG):
            qs = qs.filter(food_type=food_type)
        elif is_veg in ("true", "false"):
            qs = qs.filter(
                food_type=MenuItem.FoodType.VEG if is_veg == "true" else MenuItem.FoodType.NON_VEG
            )
        if is_available in ("true", "false"):
            qs = qs.filter(is_available=(is_available == "true"))
        if is_active in ("true", "false"):
            qs = qs.filter(is_active=(is_active == "true"))
        return qs


class MenuItemDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve (Kitchen/Admin) or update/delete a menu item (Admin)."""

    serializer_class = MenuItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = MenuItem.objects.select_related("category").all()

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsKitchenOrAdmin()]
        return [IsAdminRole()]

    def perform_destroy(self, instance):
        if instance.image:
            instance.image.delete(save=False)
        instance.delete()


class MenuItemAvailabilityView(APIView):
    """Toggle or set food item availability (Admin and Kitchen Staff)."""

    permission_classes = [IsKitchenOrAdmin]

    def patch(self, request, pk):
        item = get_object_or_404(MenuItem, pk=pk)
        if "is_available" in request.data:
            serializer = MenuItemAvailabilitySerializer(
                item, data={"is_available": request.data["is_available"]}, partial=True
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
        else:
            item.is_available = not item.is_available
            item.save(update_fields=["is_available", "updated_at"])
            serializer = MenuItemAvailabilitySerializer(item)

        # Phase 5 will hook Channels `menu_updates` broadcast here inside transaction.on_commit.
        return Response(serializer.data, status=status.HTTP_200_OK)
