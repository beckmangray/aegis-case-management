"""Django application configuration for the cases app."""

from __future__ import annotations

from django.apps import AppConfig


class CasesConfig(AppConfig):
    """Register the cases application and its default primary key type."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "cases"