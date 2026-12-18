"""Structured JSON logging configuration and request trace middleware."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from contextvars import ContextVar

import structlog
from django.http import HttpRequest, HttpResponse

TRACE_ID_HEADER = "X-Trace-Id"
DEFAULT_TRACE_ID = "system"
TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

SENSITIVE_LOG_FIELDS: frozenset[str] = frozenset(
    {
        "title",
        "summary",
        "note",
        "patient_ref",
        "actor",
        "created_by",
        "assigned_to",
        "body",
        "payload",
    },
)

_trace_id_var: ContextVar[str] = ContextVar("trace_id", default=DEFAULT_TRACE_ID)


def get_trace_id() -> str:
    """Return the active trace identifier for the current execution context.

    Returns:
        The request or job trace identifier.
    """
    return _trace_id_var.get()


def _scrub_sensitive_structure(
    value: object,
    *,
    sensitive_lower: frozenset[str],
) -> object:
    """Recursively remove sensitive keys from nested mappings and sequences.

    Args:
        value: Arbitrary log event fragment.
        sensitive_lower: Lowercased sensitive field names.

    Returns:
        Structure with sensitive keys stripped at any depth.
    """
    if isinstance(value, dict):
        return {
            key: _scrub_sensitive_structure(item, sensitive_lower=sensitive_lower)
            for key, item in value.items()
            if key.lower() not in sensitive_lower
        }
    if isinstance(value, list):
        return [
            _scrub_sensitive_structure(item, sensitive_lower=sensitive_lower) for item in value
        ]
    if isinstance(value, tuple):
        return tuple(
            _scrub_sensitive_structure(item, sensitive_lower=sensitive_lower) for item in value
        )
    return value


def redact_sensitive_fields(
    _logger: logging.Logger,
    _method_name: str,
    event_dict: dict[str, object],
) -> dict[str, object]:
    """Remove sensitive clinical or personal text fields from log events.

    Args:
        _logger: Standard library logger emitting the event.
        _method_name: Structlog method name for the log level.
        event_dict: Mutable event payload prior to JSON rendering.

    Returns:
        Event dictionary with sensitive keys removed using case-insensitive matching.
    """
    sensitive_lower = frozenset(field_name.lower() for field_name in SENSITIVE_LOG_FIELDS)
    return {
        key: _scrub_sensitive_structure(value, sensitive_lower=sensitive_lower)
        for key, value in event_dict.items()
        if key.lower() not in sensitive_lower
    }


def configure_structlog(*, service_name: str, app_env: str) -> None:
    """Configure structlog to emit one JSON object per log event.

    Args:
        service_name: Service identifier included on every event.
        app_env: Deployment environment label included on every event.
    """

    def add_required_fields(
        _logger: logging.Logger,
        method_name: str,
        event_dict: dict[str, object],
    ) -> dict[str, object]:
        event_dict["level"] = method_name
        event_dict["service"] = service_name
        event_dict["env"] = app_env
        event_dict["trace_id"] = get_trace_id()
        if "event" in event_dict:
            event_dict["message"] = event_dict.pop("event")
        return event_dict

    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
            add_required_fields,
            structlog.processors.format_exc_info,
            redact_sensitive_fields,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


class RequestTraceMiddleware:
    """Attach a per-request trace identifier to logs and HTTP responses."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        """Store the next middleware or view callable.

        Args:
            get_response: Downstream Django request handler.
        """
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Bind a trace identifier for the request lifetime and echo it in the response.

        Args:
            request: Incoming HTTP request.

        Returns:
            HTTP response with the ``X-Trace-Id`` header set.
        """
        incoming_trace = request.headers.get(TRACE_ID_HEADER, "").strip()
        if incoming_trace and TRACE_ID_PATTERN.fullmatch(incoming_trace):
            trace_id = incoming_trace
        else:
            trace_id = uuid.uuid4().hex[:12]
        token = _trace_id_var.set(trace_id)
        try:
            response = self.get_response(request)
        finally:
            _trace_id_var.reset(token)
        response[TRACE_ID_HEADER] = trace_id
        return response
