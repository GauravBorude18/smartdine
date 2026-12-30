"""Root URL configuration for SmartDine."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import HttpResponse, JsonResponse
from django.urls import include, path, re_path
from django.views.static import serve


def api_root(_request):
    """Root API status and endpoint index."""
    return JsonResponse(
        {
            "service": "SmartDine API",
            "phase": 7,
            "endpoints": {
                "health": "/api/v1/health/",
                "login": "/api/v1/auth/login/",
                "refresh": "/api/v1/auth/refresh/",
                "logout": "/api/v1/auth/logout/",
                "me": "/api/v1/auth/me/",
                "staff": "/api/v1/staff/",
                "tables": "/api/v1/tables/",
                "menu_categories": "/api/v1/menu/categories/",
                "menu_items": "/api/v1/menu/items/",
                "public_menu": "/api/v1/public/menu/",
                "public_loyalty_send_otp": "/api/v1/public/loyalty/send-otp/",
                "public_loyalty_verify_otp": "/api/v1/public/loyalty/verify-otp/",
                "public_loyalty_profile": "/api/v1/public/loyalty/profile/",
                "public_order_discount_preview": "/api/v1/public/orders/preview-discount/",
                "public_orders": "/api/v1/public/orders/",
                "kitchen_orders": "/api/v1/kitchen/orders/",
                "admin_orders": "/api/v1/admin/orders/",
                "admin_discounts": "/api/v1/admin/discounts/",
                "admin_discount_usages": "/api/v1/admin/discount-usages/",
                "admin_coupon_analytics": "/api/v1/admin/coupon-analytics/",
                "admin_coupon_analytics_export": "/api/v1/admin/coupon-analytics/export/",
                "public_loyalty_rewards": "/api/v1/public/loyalty/rewards/",
                "public_loyalty_conversion_offer": "/api/v1/public/loyalty/conversion-offer/",
                "admin_reward_config": "/api/v1/admin/rewards/config/",
                "admin_reward_analytics": "/api/v1/admin/rewards/analytics/",
                "billing_settings": "/api/v1/billing/settings/",
                "billing_invoices": "/api/v1/billing/invoices/",
                "billing_alerts": "/api/v1/billing/alerts/",
                "public_billing_invoices": "/api/v1/public/billing/invoices/",
                "waiter_dashboard": "/api/v1/waiter/dashboard/",
                "public_service_requests": "/api/v1/public/service-requests/",
                "admin_service_overview": "/api/v1/admin/service/overview/",
                "admin": "/admin/",
            },
        }
    )


def health_check(_request):
    """Lightweight liveness endpoint for API verification."""
    return JsonResponse({"status": "ok", "service": "SmartDine API"})


def spa_index_view(_request):
    """Serve compiled React SPA index.html when configured for single-site hosting."""
    dist_dir = getattr(settings, "FRONTEND_DIST_DIR", None)
    if dist_dir:
        index_path = dist_dir / "index.html"
        if index_path.exists():
            return HttpResponse(index_path.read_text(encoding="utf-8"), content_type="text/html")
    return api_root(_request)


urlpatterns = [
    path(
        "",
        spa_index_view if getattr(settings, "SERVE_FRONTEND_SPA", False) else api_root,
        name="api-root",
    ),
    path("admin/", admin.site.urls),
    path("api/v1/health/", health_check, name="health-check"),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.tables.urls")),
    path("api/v1/", include("apps.menu.urls")),
    path("api/v1/", include("apps.loyalty.urls")),
    path("api/v1/", include("apps.orders.urls")),
    path("api/v1/", include("apps.billing.urls")),
    path("api/v1/", include("apps.waiter.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif getattr(settings, "SERVE_MEDIA", False):
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]

if getattr(settings, "SERVE_FRONTEND_SPA", False):
    urlpatterns += [
        re_path(r"^(?!api/|admin/|static/|media/|ws/).+$", spa_index_view, name="spa-fallback"),
    ]
