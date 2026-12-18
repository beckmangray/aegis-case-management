"""Global DRF exception normalization for JSON API responses."""

from __future__ import annotations

from typing import Any

import structlog
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import (
    MethodNotAllowed,
    NotFound,
    ParseError,
    UnsupportedMediaType,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_default_handler

from cases.exceptions import CaseServiceError
from config.logging import get_trace_id

logger = structlog.get_logger()

INVALID_PAGE_MESSAGE = "Invalid page."


def _sanitize_validation_fields(detail: Any) -> dict[str, list[str]]:
    """Convert DRF validation detail into field names and constraint strings only.

    Args:
        detail: ValidationError detail payload from DRF.

    Returns:
        Mapping of field names to lists of human-readable constraint messages.
    """
    if not isinstance(detail, dict):
        return {"non_field_errors": ["The request payload failed validation."]}

    sanitized: dict[str, list[str]] = {}
    for field_name, messages in detail.items():
        message_list = messages if isinstance(messages, list) else [messages]
        constraint_strings: list[str] = []
        for message in message_list:
            if isinstance(message, dict):
                constraint_strings.append("The field value failed validation.")
            elif isinstance(message, str):
                constraint_strings.append(message)
            else:
                constraint_strings.append("The field value failed validation.")
        sanitized[str(field_name)] = constraint_strings
    return sanitized


def _is_invalid_pagination_page(exc: NotFound | Http404) -> bool:
    """Detect DRF invalid page errors raised by paginators.

    Args:
        exc: NotFound or Http404 instance from DRF or Django.

    Returns:
        True when the failure is an out-of-range pagination page.
    """
    if isinstance(exc, NotFound):
        detail_text = str(exc.detail)
        return INVALID_PAGE_MESSAGE in detail_text
    return False


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Normalize exceptions into stable JSON error envelopes.

    Args:
        exc: Unhandled or DRF-wrapped exception.
        context: DRF exception context including the view and request.

    Returns:
        Response with error_code and detail, or None to defer to default handling.
    """
    if isinstance(exc, CaseServiceError):
        logger.warning(
            "Case service request rejected",
            error_code=exc.error_code,
            status_code=exc.http_status,
        )
        return Response(
            {"error_code": exc.error_code, "detail": exc.detail},
            status=exc.http_status,
        )

    if isinstance(exc, ParseError):
        return Response(
            {
                "error_code": "MALFORMED_JSON",
                "detail": "The request body is not valid JSON.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if isinstance(exc, ValidationError):
        return Response(
            {
                "error_code": "VALIDATION_ERROR",
                "detail": "The request payload failed validation.",
                "fields": _sanitize_validation_fields(exc.detail),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if isinstance(exc, NotFound):
        if _is_invalid_pagination_page(exc):
            return Response(
                {
                    "error_code": "INVALID_PAGE",
                    "detail": "The requested page does not exist.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {
                "error_code": "NOT_FOUND",
                "detail": "The requested resource was not found.",
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    if isinstance(exc, Http404):
        return Response(
            {
                "error_code": "NOT_FOUND",
                "detail": "The requested resource was not found.",
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    if isinstance(exc, MethodNotAllowed):
        return Response(
            {
                "error_code": "METHOD_NOT_ALLOWED",
                "detail": "This HTTP method is not allowed for this endpoint.",
            },
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    if isinstance(exc, UnsupportedMediaType):
        return Response(
            {
                "error_code": "UNSUPPORTED_MEDIA_TYPE",
                "detail": "The request content type must be application/json.",
            },
            status=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )

    response = drf_default_handler(exc, context)
    if response is not None:
        return Response(
            {
                "error_code": "API_ERROR",
                "detail": "The request could not be processed.",
            },
            status=response.status_code,
        )

    logger.error(
        "Unhandled API exception",
        exception_type=type(exc).__name__,
        trace_id=get_trace_id(),
    )
    return Response(
        {
            "error_code": "INTERNAL_SERVER_ERROR",
            "detail": "An unexpected internal error occurred.",
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )