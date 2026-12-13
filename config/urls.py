"""Project URL configuration."""

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from config.ratelimit import rate_limit

# The login view is rate limited here (not inside Django) so brute-force
# attempts are throttled without a third-party dependency.
login_view = rate_limit("login", "RATELIMIT_LOGIN")(auth_views.LoginView.as_view())

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", login_view, name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("approvals.urls")),
]

if settings.ENABLE_DEBUG_TOOLBAR:
    urlpatterns += [path("__debug__/", include("debug_toolbar.urls"))]
