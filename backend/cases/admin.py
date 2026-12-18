"""Read-only Django admin registrations for case audit visibility."""

from __future__ import annotations

from django.contrib import admin

from cases.models import Case, CaseTransition


class ReadOnlyModelAdmin(admin.ModelAdmin):
    """Admin base class that blocks create, update, and delete actions."""

    def has_add_permission(self, request: object) -> bool:
        """Disallow creating rows through the admin interface.

        Args:
            request: Incoming admin HTTP request.

        Returns:
            Always False to enforce service-layer writes only.
        """
        return False

    def has_change_permission(self, request: object, obj: object | None = None) -> bool:
        """Disallow editing rows through the admin interface.

        Args:
            request: Incoming admin HTTP request.
            obj: Optional model instance being accessed.

        Returns:
            Always False to enforce service-layer writes only.
        """
        return False

    def has_delete_permission(self, request: object, obj: object | None = None) -> bool:
        """Disallow deleting rows through the admin interface.

        Args:
            request: Incoming admin HTTP request.
            obj: Optional model instance being accessed.

        Returns:
            Always False to protect immutable workflow history.
        """
        return False


@admin.register(Case)
class CaseAdmin(ReadOnlyModelAdmin):
    """Browse-only admin view for case records."""

    list_display = (
        "case_number",
        "status",
        "priority",
        "patient_ref",
        "created_at",
        "version",
    )
    list_filter = ("status", "priority")
    search_fields = ("case_number", "patient_ref", "title")
    readonly_fields = [field.name for field in Case._meta.fields]


@admin.register(CaseTransition)
class CaseTransitionAdmin(ReadOnlyModelAdmin):
    """Browse-only admin view for transition history."""

    list_display = ("case", "sequence", "from_status", "to_status", "actor", "created_at")
    list_filter = ("to_status",)
    readonly_fields = [field.name for field in CaseTransition._meta.fields]