"""Production settings for SmartDine (Single-Site Render + TiDB Cloud / MySQL + Daphne ASGI)."""

import os
from pathlib import Path

from .base import *  # noqa: F401, F403

DEBUG = False
SERVE_FRONTEND_SPA = os.getenv("SERVE_FRONTEND_SPA", "True").lower() == "true"
SERVE_MEDIA = os.getenv("SERVE_MEDIA", "True").lower() == "true"
FRONTEND_DIST_DIR = Path(
    os.getenv("FRONTEND_DIST_DIR", str(BASE_DIR.parent / "frontend" / "dist"))
)

# Render injects RENDER_EXTERNAL_HOSTNAME automatically
_render_host = (os.getenv("RENDER_EXTERNAL_HOSTNAME") or "").strip()
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

if not os.getenv("FRONTEND_BASE_URL") and _render_host:
    FRONTEND_BASE_URL = f"https://{_render_host}"

if _render_host:
    _render_origin = f"https://{_render_host}"
    if _render_origin not in CORS_ALLOWED_ORIGINS:
        CORS_ALLOWED_ORIGINS.append(_render_origin)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if _render_host and f"https://{_render_host}" not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(f"https://{_render_host}")

# WhiteNoise middleware for Django static + compiled React Vite assets
if "whitenoise.middleware.WhiteNoiseMiddleware" not in MIDDLEWARE:
    _sec_idx = MIDDLEWARE.index("django.middleware.security.SecurityMiddleware")
    MIDDLEWARE.insert(_sec_idx + 1, "whitenoise.middleware.WhiteNoiseMiddleware")

if FRONTEND_DIST_DIR.exists():
    WHITENOISE_ROOT = str(FRONTEND_DIST_DIR)

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

# TiDB Cloud / External Cloud MySQL TLS configuration + bounded connection reuse
_db_host = DATABASES["default"].get("HOST", "")
_is_tidb = "tidbcloud.com" in _db_host.lower()
if os.getenv("DB_ENGINE") or _is_tidb:
    DATABASES["default"]["ENGINE"] = os.getenv("DB_ENGINE", "django_tidb")
DATABASES["default"]["CONN_MAX_AGE"] = int(os.getenv("DB_CONN_MAX_AGE", "60"))
_use_db_ssl = (
    os.getenv("DB_SSL_ENABLED", "").lower() == "true"
    or _is_tidb
)
_db_ssl_ca = os.getenv("DB_SSL_CA", "").strip()
if _use_db_ssl and not _db_ssl_ca:
    for _candidate in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/ssl/cert.pem",
        "/etc/pki/tls/certs/ca-bundle.crt",
    ):
        if Path(_candidate).exists():
            _db_ssl_ca = _candidate
            break
    if not _db_ssl_ca:
        try:
            import certifi

            _db_ssl_ca = certifi.where()
        except ImportError:
            _db_ssl_ca = ""

if _db_ssl_ca and Path(_db_ssl_ca).exists():
    DATABASES["default"].setdefault("OPTIONS", {})
    DATABASES["default"]["OPTIONS"]["ssl"] = {"ca": _db_ssl_ca}

# Channels fallback to InMemory when external REDIS_URL is not configured in single-instance deploy
_redis_url = (os.getenv("REDIS_URL") or "").strip()
if not _redis_url or os.getenv("USE_IN_MEMORY_CHANNELS", "").lower() == "true":
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        }
    }

# Reverse-proxy HTTPS & Security Hardening
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", "True").lower() == "true"
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/$"]
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
