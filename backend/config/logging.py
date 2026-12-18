"""Structured JSON logging configuration and request trace middleware."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from contextvars import ContextVar

import structlog
from django.http import HttpRequest, HttpResponse

TRACE_ID_HEADER = "X-Trace-Id"
DEFAULT_TRACE_ID = "system"

_trace_id_var: ContextVar[str] = ContextVar("trace_id", default=DEFAULT_TRACE_ID)


def get_trace_id() -> str:
    """Return the active trace identifier for the current execution context.

    Returns:
        The request or job trace identifier.
    """
    return _trace_id_var.get()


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
        trace_id = incoming_trace[:64] if incoming_trace else uuid.uuid4().hex[:12]
        token = _trace_id_var.set(trace_id)
        try:
            response = self.get_response(request)
        finally:
            _trace_id_var.reset(token)
        response[TRACE_ID_HEADER] = trace_id
        return response
