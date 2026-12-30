"""Category and MenuItem models for SmartDine digital menu."""

from django.db import models


class Category(models.Model):
    """Food or beverage category displayed on the digital menu."""

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="category_images/", blank=True, null=True)
    display_order = models.PositiveIntegerField(default=0, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "menu_category"
        ordering = ["display_order", "name"]
        verbose_name_plural = "Categories"

    def __str__(self) -> str:
        return self.name


class MenuItem(models.Model):
    """Individual dish or beverage managed by Admin and toggled by Kitchen/Admin."""

    class FoodType(models.TextChoices):
        VEG = "VEG", "Veg"
        NON_VEG = "NON_VEG", "Non-Veg"

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="items",
    )
    name = models.CharField(max_length=150, db_index=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    food_type = models.CharField(
        max_length=10,
        choices=FoodType.choices,
        default=FoodType.VEG,
        db_index=True,
    )
    image = models.ImageField(upload_to="menu_images/", blank=True, null=True)
    is_available = models.BooleanField(default=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_taxable = models.BooleanField(default=True)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    preparation_time = models.PositiveIntegerField(blank=True, null=True, default=15)
    display_order = models.PositiveIntegerField(default=0, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "menu_item"
        ordering = ["category__display_order", "display_order", "name"]

    def __str__(self) -> str:
        return f"{self.name} (₹{self.price})"

    @property
    def is_veg(self) -> bool:
        return self.food_type == self.FoodType.VEG
