"""URL routes for customer loyalty OTP/discount preview and Admin discount management."""

from django.urls import path

from .views import (
    AdminCouponAnalyticsExportView,
    AdminCouponAnalyticsView,
    AdminDiscountDetailView,
    AdminDiscountListCreateView,
    AdminDiscountToggleView,
    AdminDiscountUsageListView,
    AdminRewardAnalyticsView,
    AdminRewardConfigView,
    PublicConversionOfferView,
    PublicCustomerRewardsView,
    PublicLoyaltyProfileView,
    PublicLoyaltySendOTPView,
    PublicLoyaltyVerifyOTPView,
    PublicOrderDiscountPreviewView,
)

urlpatterns = [
    path("public/loyalty/send-otp/", PublicLoyaltySendOTPView.as_view(), name="public-loyalty-send-otp"),
    path("public/loyalty/verify-otp/", PublicLoyaltyVerifyOTPView.as_view(), name="public-loyalty-verify-otp"),
    path("public/loyalty/profile/", PublicLoyaltyProfileView.as_view(), name="public-loyalty-profile"),
    path("public/loyalty/rewards/", PublicCustomerRewardsView.as_view(), name="public-loyalty-rewards"),
    path("public/loyalty/conversion-offer/", PublicConversionOfferView.as_view(), name="public-loyalty-conversion-offer"),
    path("public/orders/preview-discount/", PublicOrderDiscountPreviewView.as_view(), name="public-order-discount-preview"),
    path("admin/discounts/", AdminDiscountListCreateView.as_view(), name="admin-discount-list-create"),
    path("admin/discounts/<int:pk>/", AdminDiscountDetailView.as_view(), name="admin-discount-detail"),
    path("admin/discounts/<int:pk>/toggle/", AdminDiscountToggleView.as_view(), name="admin-discount-toggle"),
    path("admin/discounts/<int:pk>/usages/", AdminDiscountUsageListView.as_view(), name="admin-discount-usage-detail"),
    path("admin/discount-usages/", AdminDiscountUsageListView.as_view(), name="admin-discount-usage-list"),
    path("admin/coupon-analytics/", AdminCouponAnalyticsView.as_view(), name="admin-coupon-analytics"),
    path(
        "admin/coupon-analytics/export/",
        AdminCouponAnalyticsExportView.as_view(),
        name="admin-coupon-analytics-export",
    ),
    path("admin/rewards/config/", AdminRewardConfigView.as_view(), name="admin-reward-config"),
    path("admin/rewards/analytics/", AdminRewardAnalyticsView.as_view(), name="admin-reward-analytics"),
]
