"""Integration tests for the readiness health endpoint."""

from __future__ import annotations

import json

import pytest
from django.db import DatabaseError

from config.urls import health_check


@pytest.mark.django_db
def test_health_check_returns_ok_when_database_is_reachable(rf) -> None:
    """Healthy database connectivity returns HTTP 200."""
    response = health_check(rf.get("/api/health/"))
    assert response.status_code == 200
    assert json.loads(response.content) == {"status": "ok", "database": "ok"}


@pytest.mark.django_db
def test_health_check_returns_database_unavailable_on_database_error(rf, mocker) -> None:
    """Database failures return HTTP 503 with ``DATABASE_UNAVAILABLE``."""
    cursor = mocker.Mock()
    cursor.execute.side_effect = DatabaseError("simulated outage")
    connection = mocker.MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    mocker.patch("config.urls.connection", connection)

    response = health_check(rf.get("/api/health/"))
    assert response.status_code == 503
    payload = json.loads(response.content)
    assert payload["error_code"] == "DATABASE_UNAVAILABLE"
    assert "detail" in payload