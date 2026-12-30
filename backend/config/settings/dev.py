"""Local development settings for SmartDine."""

import socket
from urllib.parse import urlparse

from .base import *  # noqa: F401, F403

DEBUG = True


def _is_redis_reachable() -> bool:
    redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    parsed = urlparse(redis_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 6379
    try:
        with socket.create_connection((host, port), timeout=0.15):
            return True
    except OSError:
        return False


if not _is_redis_reachable():
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        }
    }
