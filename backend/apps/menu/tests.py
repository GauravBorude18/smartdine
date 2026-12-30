"""Unit tests for Phase 3 Category & MenuItem CRUD, validation, RBAC, and Public Menu filtering."""

import shutil
import tempfile
from decimal import Decimal
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User

from .models import Category, MenuItem


def _make_test_image(filename="dish.png", fmt="PNG"):
    buf = BytesIO()
    Image.new("RGB", (64, 64), color="#ea580c").save(buf, format=fmt)
    buf.seek(0)
    return SimpleUploadedFile(filename, buf.read(), content_type="image/png")


class MenuCRUDTests(APITestCase):
    """Verify Admin menu CRUD, validation, Kitchen availability, and Public Menu filtering."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_media, ignore_errors=True)

        self.admin = User.objects.create_user(
            username="admin_menu",
            email="admin_menu@smartdine.in",
            password="StrongPass123!",
            full_name="Admin Menu",
            role=User.Role.ADMIN,
        )
        self.kitchen = User.objects.create_user(
            username="kitchen_menu",
            email="kitchen_menu@smartdine.in",
            password="StrongPass123!",
            full_name="Kitchen Menu",
            role=User.Role.KITCHEN,
        )

    def test_unauthenticated_menu_requests_return_401(self):
        cat = Category.objects.create(name="Soups", display_order=1)
        item = MenuItem.objects.create(category=cat, name="Tomato Soup", price=Decimal("110.00"))

        for method, url, payload in [
            ("get", reverse("category-list-create"), None),
            ("post", reverse("category-list-create"), {"name": "New Cat"}),
            ("get", reverse("menuitem-list-create"), None),
            ("post", reverse("menuitem-list-create"), {"category": cat.id, "name": "New", "price": "50.00"}),
            ("patch", reverse("menuitem-availability", args=[item.id]), {"is_available": False}),
        ]:
            resp = getattr(self.client, method)(url, payload, format="json")
            self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_admin_category_and_item_crud_with_and_without_image(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.client.force_authenticate(user=self.admin)

            # Category WITHOUT image (multipart FormData).
            cat_no_img = self.client.post(
                reverse("category-list-create"),
                {"name": "Quick Bites", "description": "Snacks", "display_order": 0},
                format="multipart",
            )
            self.assertEqual(cat_no_img.status_code, status.HTTP_201_CREATED)
            self.assertIsNone(cat_no_img.data["image_url"])

            # Item WITHOUT image (multipart FormData).
            item_no_img = self.client.post(
                reverse("menuitem-list-create"),
                {
                    "category": cat_no_img.data["id"],
                    "name": "Masala Papad",
                    "price": "60.00",
                    "food_type": MenuItem.FoodType.VEG,
                },
                format="multipart",
            )
            self.assertEqual(item_no_img.status_code, status.HTTP_201_CREATED)
            self.assertIsNone(item_no_img.data["image_url"])

            # Category WITH image.
            cat_resp = self.client.post(
                reverse("category-list-create"),
                {
                    "name": "Main Course",
                    "description": "Hearty Indian mains",
                    "display_order": 1,
                    "image": _make_test_image("cat.png"),
                },
                format="multipart",
            )
            self.assertEqual(cat_resp.status_code, status.HTTP_201_CREATED)
            self.assertTrue(cat_resp.data["image_url"])
            cat_id = cat_resp.data["id"]

            # Duplicate category name (case-insensitive) is rejected.
            dup_cat = self.client.post(
                reverse("category-list-create"),
                {"name": "main course"},
                format="json",
            )
            self.assertEqual(dup_cat.status_code, status.HTTP_400_BAD_REQUEST)

            # Invalid price (<= 0) is rejected.
            bad_price = self.client.post(
                reverse("menuitem-list-create"),
                {
                    "category": cat_id,
                    "name": "Free Dish",
                    "price": "0.00",
                    "food_type": MenuItem.FoodType.VEG,
                },
                format="json",
            )
            self.assertEqual(bad_price.status_code, status.HTTP_400_BAD_REQUEST)

            # Invalid food_type is rejected.
            bad_food_type = self.client.post(
                reverse("menuitem-list-create"),
                {
                    "category": cat_id,
                    "name": "Mystery Dish",
                    "price": "199.00",
                    "food_type": "INVALID_TYPE",
                },
                format="json",
            )
            self.assertEqual(bad_food_type.status_code, status.HTTP_400_BAD_REQUEST)

            # Valid item creation with image, Decimal price, food_type, preparation_time.
            item_resp = self.client.post(
                reverse("menuitem-list-create"),
                {
                    "category": cat_id,
                    "name": "Paneer Tikka",
                    "description": "Chargrilled cottage cheese",
                    "price": "280.00",
                    "food_type": MenuItem.FoodType.VEG,
                    "preparation_time": 20,
                    "display_order": 1,
                    "image": _make_test_image(),
                },
                format="multipart",
            )
            self.assertEqual(item_resp.status_code, status.HTTP_201_CREATED)
            self.assertEqual(item_resp.data["food_type"], MenuItem.FoodType.VEG)
            self.assertTrue(item_resp.data["is_veg"])
            self.assertTrue(item_resp.data["image_url"])
            item_id = item_resp.data["id"]

            # Update item via PATCH.
            patch_resp = self.client.patch(
                reverse("menuitem-detail", args=[item_id]),
                {"price": "295.00", "food_type": MenuItem.FoodType.NON_VEG},
                format="json",
            )
            self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
            self.assertEqual(patch_resp.data["price"], "295.00")
            self.assertEqual(patch_resp.data["food_type"], MenuItem.FoodType.NON_VEG)

            # Protected category deletion fails cleanly with 400.
            del_cat = self.client.delete(reverse("category-detail", args=[cat_id]))
            self.assertEqual(del_cat.status_code, status.HTTP_400_BAD_REQUEST)

            # Reject invalid non-image uploads.
            bad_file = SimpleUploadedFile("script.txt", b"not an image", content_type="text/plain")
            bad_resp = self.client.patch(
                reverse("menuitem-detail", args=[item_id]),
                {"image": bad_file},
                format="multipart",
            )
            self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

            # Delete item then delete empty category.
            del_item = self.client.delete(reverse("menuitem-detail", args=[item_id]))
            self.assertEqual(del_item.status_code, status.HTTP_204_NO_CONTENT)
            del_cat_ok = self.client.delete(reverse("category-detail", args=[cat_id]))
            self.assertEqual(del_cat_ok.status_code, status.HTTP_204_NO_CONTENT)

    def test_kitchen_can_toggle_availability_but_cannot_mutate_catalog(self):
        cat = Category.objects.create(name="Beverages", display_order=2)
        item = MenuItem.objects.create(
            category=cat,
            name="Masala Chai",
            price=Decimal("40.00"),
            food_type=MenuItem.FoodType.VEG,
        )

        self.client.force_authenticate(user=self.kitchen)

        for method, url, payload in [
            ("post", reverse("category-list-create"), {"name": "Desserts"}),
            ("patch", reverse("category-detail", args=[cat.id]), {"name": "Drinks"}),
            ("delete", reverse("category-detail", args=[cat.id]), None),
            ("post", reverse("menuitem-list-create"), {"category": cat.id, "name": "Cold Coffee", "price": "120.00"}),
            ("patch", reverse("menuitem-detail", args=[item.id]), {"price": "50.00"}),
            ("delete", reverse("menuitem-detail", args=[item.id]), None),
        ]:
            resp = getattr(self.client, method)(url, payload, format="json")
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        toggle_resp = self.client.patch(
            reverse("menuitem-availability", args=[item.id]),
            {"is_available": False},
            format="json",
        )
        self.assertEqual(toggle_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(toggle_resp.data["is_available"])
        self.assertFalse(MenuItem.objects.get(id=item.id).is_available)

    def test_public_menu_hides_inactive_and_unavailable_and_supports_filters(self):
        active_cat = Category.objects.create(name="Starters", display_order=1, is_active=True)
        inactive_cat = Category.objects.create(name="Seasonal", display_order=2, is_active=False)

        veg_item = MenuItem.objects.create(
            category=active_cat,
            name="Paneer Chilli",
            price=Decimal("220.00"),
            food_type=MenuItem.FoodType.VEG,
            is_available=True,
            is_active=True,
        )
        non_veg_item = MenuItem.objects.create(
            category=active_cat,
            name="Chicken Tikka",
            price=Decimal("290.00"),
            food_type=MenuItem.FoodType.NON_VEG,
            is_available=True,
            is_active=True,
        )
        # Hidden items: unavailable, inactive, and item inside inactive category.
        MenuItem.objects.create(
            category=active_cat,
            name="Sold Out Fries",
            price=Decimal("120.00"),
            is_available=False,
            is_active=True,
        )
        MenuItem.objects.create(
            category=active_cat,
            name="Archived Soup",
            price=Decimal("140.00"),
            is_available=True,
            is_active=False,
        )
        MenuItem.objects.create(
            category=inactive_cat,
            name="Winter Halwa",
            price=Decimal("160.00"),
            is_available=True,
            is_active=True,
        )

        # Default public menu returns only active category and 2 active+available items.
        resp = self.client.get(reverse("public-menu-list"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data["categories"]), 1)
        self.assertEqual(resp.data["categories"][0]["id"], active_cat.id)
        returned_ids = {i["id"] for i in resp.data["items"]}
        self.assertEqual(returned_ids, {veg_item.id, non_veg_item.id})

        # Veg filter (?food_type=VEG and ?is_veg=true).
        veg_resp = self.client.get(f"{reverse('public-menu-list')}?food_type=VEG")
        self.assertEqual([i["id"] for i in veg_resp.data["items"]], [veg_item.id])

        # Search filter.
        search_resp = self.client.get(f"{reverse('public-menu-list')}?search=Chicken")
        self.assertEqual([i["id"] for i in search_resp.data["items"]], [non_veg_item.id])
