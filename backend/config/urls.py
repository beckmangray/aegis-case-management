"""Root URL routing and readiness check for the API skeleton."""

from __future__ import annotations

from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import HttpRequest, JsonResponse
from django.urls import include, path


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


def handler404(request: HttpRequest, exception: Exception) -> JsonResponse:
    """Return JSON for unmatched routes instead of Django HTML pages.

    Args:
        request: Incoming HTTP request.
        exception: Resolver exception raised by Django.

    Returns:
        JSON 404 response with stable error fields.
    """
    del request, exception
    return JsonResponse(
        {
            "error_code": "NOT_FOUND",
            "detail": "The requested endpoint was not found.",
        },
        status=404,
    )


def handler500(_request: HttpRequest) -> JsonResponse:
    """Return JSON for unhandled server errors.

    Args:
        _request: Incoming HTTP request.

    Returns:
        JSON 500 response with stable error fields.
    """
    return JsonResponse(
        {
            "error_code": "INTERNAL_SERVER_ERROR",
            "detail": "An unexpected internal error occurred.",
        },
        status=500,
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check, name="health-check"),
    path("api/", include("cases.urls")),
]
