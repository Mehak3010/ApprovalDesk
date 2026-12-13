"""A tiny cache-backed fixed-window rate limiter.

Reused from earlier work: it protects the login and upload endpoints without
adding a third-party dependency. Keys are the client IP plus a bucket name.
"""

import functools
import logging

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse

logger = logging.getLogger(__name__)


def _parse_rate(rate):
    """Turn '10/m' into (limit=10, window_seconds=60)."""
    limit, _, period = rate.partition("/")
    period = period or "m"
    window = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(period, 60)
    return int(limit), window


def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "0.0.0.0")


def rate_limit(bucket, rate_setting):
    def decorator(view):
        @functools.wraps(view)
        def wrapper(request, *args, **kwargs):
            rate = getattr(settings, rate_setting, "60/m")
            limit, window = _parse_rate(rate)
            key = f"ratelimit:{bucket}:{client_ip(request)}"
            try:
                count = cache.get_or_set(key, 0, timeout=window)
                count = cache.incr(key)
            except ValueError:
                # Key expired between get and incr; reset the window.
                cache.set(key, 1, timeout=window)
                count = 1
            if count > limit:
                logger.warning("rate limit hit bucket=%s ip=%s", bucket, client_ip(request))
                return HttpResponse(
                    "Too many requests. Please slow down and try again shortly.",
                    status=429,
                    content_type="text/plain",
                )
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
