"""Root URL routing and readiness check for the API skeleton."""

from __future__ import annotations

from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import HttpRequest, JsonResponse
from django.urls import path


def health_check(_request: HttpRequest) -> JsonResponse:
    """Verify database connectivity for Docker and local readiness checks.

    Args:
        _request: Incoming HTTP GET request.

    Returns:
        JSON response with HTTP 200 when healthy or HTTP 503 when database is unreachable.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse(
            {
                "error_code": "DATABASE_UNAVAILABLE",
                "detail": "The database connection is unavailable.",
            },
            status=503,
        )
    return JsonResponse({"status": "ok", "database": "ok"}, status=200)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check, name="health-check"),
]
