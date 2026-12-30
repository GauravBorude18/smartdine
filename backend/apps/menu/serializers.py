"""Serializers for Category and MenuItem CRUD and availability toggling."""

from decimal import Decimal
from pathlib import Path

from PIL import Image
from rest_framework import serializers

from .models import Category, MenuItem

MAX_IMAGE_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def validate_uploaded_image(image_file):
    """Validate uploaded image size, extension, and actual Pillow image integrity."""
    if image_file is None:
        return image_file
    if image_file.size > MAX_IMAGE_SIZE_BYTES:
        raise serializers.ValidationError("Image size must be 2 MB or smaller.")
    ext = Path(image_file.name).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise serializers.ValidationError("Only JPG, JPEG, PNG, and WEBP images are allowed.")
    try:
        pos = image_file.tell()
        img = Image.open(image_file)
        img.verify()
        image_file.seek(pos)
    except Exception as exc:
        raise serializers.ValidationError("Uploaded file is not a valid image.") from exc
    return image_file


def _build_image_url(serializer, image_field) -> str | None:
    if not image_field:
        return None
    request = serializer.context.get("request")
    url = image_field.url
    return request.build_absolute_uri(url) if request else url


class CategorySerializer(serializers.ModelSerializer):
    """Serializer for food categories with optional image and item count."""

    items_count = serializers.IntegerField(source="items.count", read_only=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = (
            "id",
            "name",
            "description",
            "image",
            "image_url",
            "display_order",
            "is_active",
            "items_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "image_url", "items_count", "created_at", "updated_at")

    def get_image_url(self, obj) -> str | None:
        return _build_image_url(self, obj.image)

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Category name cannot be blank.")
        qs = Category.objects.filter(name__iexact=cleaned)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A category with this name already exists.")
        return cleaned

    def validate_image(self, image_file):
        return validate_uploaded_image(image_file)


class MenuItemSerializer(serializers.ModelSerializer):
    """Serializer for creating, updating, and listing menu items."""

    category_name = serializers.CharField(source="category.name", read_only=True)
    image_url = serializers.SerializerMethodField()
    is_veg = serializers.BooleanField(read_only=True)

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "category",
            "category_name",
            "name",
            "description",
            "price",
            "food_type",
            "is_veg",
            "image",
            "image_url",
            "is_available",
            "is_active",
            "is_taxable",
            "gst_rate",
            "preparation_time",
            "display_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "category_name", "is_veg", "image_url", "created_at", "updated_at")

    def to_internal_value(self, data):
        # Support optional legacy `is_veg` boolean when `food_type` is omitted.
        if "food_type" not in data and "is_veg" in data:
            mutable = data.copy()
            raw_veg = mutable.get("is_veg")
            is_veg_bool = raw_veg if isinstance(raw_veg, bool) else str(raw_veg).lower() == "true"
            mutable["food_type"] = MenuItem.FoodType.VEG if is_veg_bool else MenuItem.FoodType.NON_VEG
            data = mutable
        return super().to_internal_value(data)

    def get_image_url(self, obj) -> str | None:
        return _build_image_url(self, obj.image)

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Dish name cannot be blank.")
        return cleaned

    def validate_price(self, value: Decimal) -> Decimal:
        if value <= Decimal("0.00"):
            raise serializers.ValidationError("Price must be greater than zero.")
        return value

    def validate_preparation_time(self, value):
        if value is not None and value < 1:
            raise serializers.ValidationError("Preparation time must be at least 1 minute.")
        return value

    def validate_image(self, image_file):
        return validate_uploaded_image(image_file)


class MenuItemAvailabilitySerializer(serializers.ModelSerializer):
    """Minimal serializer used by Admin and Kitchen Staff to toggle availability."""

    class Meta:
        model = MenuItem
        fields = ("id", "name", "is_available", "is_active", "updated_at")
        read_only_fields = ("id", "name", "is_active", "updated_at")
