"""URL routes for table management, QR downloads, and public guest sessions."""

from django.urls import path

from .views import (
    DownloadTableQRView,
    PublicGuestSessionCreateView,
    PublicGuestSessionVerifyView,
    RegenerateTableQRView,
    TableDetailView,
    TableListCreateView,
)

urlpatterns = [
    path("tables/", TableListCreateView.as_view(), name="table-list-create"),
    path("tables/<int:pk>/", TableDetailView.as_view(), name="table-detail"),
    path("tables/<int:pk>/regenerate-qr/", RegenerateTableQRView.as_view(), name="table-regenerate-qr"),
    path("tables/<int:pk>/qr-download/", DownloadTableQRView.as_view(), name="table-qr-download"),
    path(
        "public/tables/<str:qr_token>/session/",
        PublicGuestSessionCreateView.as_view(),
        name="public-guest-session-create",
    ),
    path(
        "public/guest-session/verify/",
        PublicGuestSessionVerifyView.as_view(),
        name="public-guest-session-verify",
    ),
]
