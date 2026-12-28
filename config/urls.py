"""Root URL configuration for LMS Platform."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import HttpResponseNotFound, JsonResponse
from django.urls import include, path, re_path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from rest_framework import permissions as drf_permissions

_SCHEMA_PERMISSIONS = (
    [drf_permissions.AllowAny]
    if settings.DEBUG
    else [drf_permissions.IsAdminUser]
)

from apps.core.spa import serve_spa_shell
from apps.telegram_app.views import tma_index_view
from apps.core.views_seo import robots_txt_view, sitemap_xml_view
from apps.web.views import set_language_view


def api_not_found_view(request, resource: str = "") -> JsonResponse:
    """Return structured JSON 404 for unmatched API endpoints instead of SPA HTML."""
    return JsonResponse(
        {"detail": "So'ralgan API yo'li topilmadi.", "code": "not_found"},
        status=404,
    )

urlpatterns = [
    # Django admin
    path("admin/", admin.site.urls),
    # API schema & docs (admin-only when DEBUG=False)
    path(
        "api/schema/",
        SpectacularAPIView.as_view(permission_classes=_SCHEMA_PERMISSIONS),
        name="schema",
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(
            url_name="schema",
            permission_classes=_SCHEMA_PERMISSIONS,
        ),
        name="swagger-ui",
    ),
    path(
        "api/schema/redoc/",
        SpectacularRedocView.as_view(
            url_name="schema",
            permission_classes=_SCHEMA_PERMISSIONS,
        ),
        name="redoc",
    ),
    # Health check (container orchestration)
    path("healthz/", include("apps.core.urls")),
    # App APIs (JSON) — MUST come before SPA fallback
    path("api/auth/", include("apps.accounts.urls")),
    path("api/courses/", include("apps.courses.urls")),
    path("api/tests/", include("apps.tests.urls")),
    path("api/results/", include("apps.results.urls")),
    path("api/certificates/", include("apps.certificates.urls")),
    path("api/notifications/", include("apps.notifications.urls")),
    path("api/classroom/", include("apps.webapi.urls_classroom")),
    path("api/v1/", include("apps.webapi.urls")),  # React SPA API
    # Legacy app HTML routes — serve React SPA shell
    # These apps have been updated to use serve_spa_shell()
    path("essays/", include("apps.essays.urls")),
    path("arena/", include("apps.arena.urls")),
    path("tma", tma_index_view),
    path("tma/", include("apps.telegram_app.urls")),
    path("subscribe/", include("apps.payments.urls")),
    # Games included in apps.web.urls with namespace="games"
    # Web app routes (auth, dashboard, home, password-reset, certificate-verify, games)
    # Kept for test compatibility and legacy URL namespace.
    # These serve the SPA shell via serve_spa_shell().
    path("", include("apps.web.urls")),
    # Language switching (used by tests and server-side rendering)
    path("set-language/<str:lang>/", set_language_view, name="set-language"),
    # In-app admin panel (staff / role='admin' only) — serves SPA shell
    path("control-panel/", include("apps.panel.urls")),
    # SEO sitemap & robots
    path("sitemap.xml", sitemap_xml_view, name="sitemap-xml"),
    path("robots.txt", robots_txt_view, name="robots-txt"),
    # Unmatched API prefixes must return JSON 404, never the HTML SPA shell.
    re_path(
        r"^(?:api|tma/api|essays/api|arena/api|subscribe/api)(?:/.*)?$",
        api_not_found_view,
        name="api-not-found",
    ),
    # SPA fallback — catches all remaining routes and serves React SPA shell
    # This must be LAST so it doesn't intercept API/admin/static/media paths
    path("", serve_spa_shell, name="spa-shell"),
    path("<path:resource>", serve_spa_shell, name="spa-shell-deep"),
]

# Serve media files in development (prepended: the SPA catch-all above
# would otherwise swallow /media/ requests)
if settings.DEBUG:
    urlpatterns = [
        path(f"{settings.MEDIA_URL.strip('/')}/certificates/private/<path:resource>",
             lambda request, resource: HttpResponseNotFound()),
        *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
        *urlpatterns,
    ]
