"""Request and response serializers for the clinical cases API."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from cases.exceptions import ReadOnlyFieldError
from cases.models import (
    MAX_NOTE_LENGTH,
    MAX_SUMMARY_LENGTH,
    Case,
    CasePriority,
    CaseStatus,
    CaseTransition,
)
from cases.services import get_allowed_next_statuses, is_case_editable

CREATE_ALLOWED_FIELDS = frozenset(
    {"patient_ref", "title", "created_by", "summary", "priority", "assigned_to"},
)
UPDATE_ALLOWED_FIELDS = frozenset(
    {"title", "summary", "priority", "assigned_to", "expected_version"},
)
TRANSITION_ALLOWED_FIELDS = frozenset({"to_status", "actor", "note", "expected_version"})


def _reject_unknown_keys(
    *,
    payload: dict[str, Any],
    allowed_fields: frozenset[str],
    patch_patient_ref_error: bool = False,
) -> None:
    """Reject disallowed keys before field-level validation runs.

    Args:
        payload: Raw request mapping.
        allowed_fields: Acceptable top-level keys for the operation.
        patch_patient_ref_error: When True, patient_ref maps to PATIENT_REF_IMMUTABLE.

    Raises:
        ReadOnlyFieldError: When a disallowed or read-only key is present.
    """
    for key in payload:
        if key in allowed_fields:
            continue
        if key == "status":
            raise ReadOnlyFieldError(
                error_code="STATUS_READ_ONLY",
                detail="The status field cannot be changed through this endpoint.",
            )
        if key == "patient_ref" and patch_patient_ref_error:
            raise ReadOnlyFieldError(
                error_code="PATIENT_REF_IMMUTABLE",
                detail="The patient_ref field cannot be changed after creation.",
            )
        raise ReadOnlyFieldError(
            error_code="READ_ONLY_FIELD",
            detail="One or more submitted fields are read-only.",
        )


def _require_non_blank_string(
    *,
    field_name: str,
    value: Any,
    max_length: int,
) -> str:
    """Validate a required trimmed string field.

    Args:
        field_name: Serializer field name for error reporting.
        value: Raw input value.
        max_length: Maximum allowed length after trimming.

    Returns:
        Trimmed string value.

    Raises:
        ValidationError: When null, blank, or too long.
    """
    if value is None:
        raise serializers.ValidationError({field_name: ["This field may not be null."]})
    if not isinstance(value, str):
        raise serializers.ValidationError({field_name: ["This field must be a string."]})
    trimmed = value.strip()
    if not trimmed:
        raise serializers.ValidationError({field_name: ["This field may not be blank."]})
    if len(trimmed) > max_length:
        raise serializers.ValidationError(
            {field_name: [f"Ensure this field has no more than {max_length} characters."]},
        )
    return trimmed


def _optional_trimmed_string(
    *,
    field_name: str,
    value: Any,
    max_length: int,
    allow_blank: bool = True,
) -> str:
    """Validate an optional trimmed string field.

    Args:
        field_name: Serializer field name for error reporting.
        value: Raw input value.
        max_length: Maximum allowed length after trimming.
        allow_blank: Whether an empty string is permitted.

    Returns:
        Trimmed string value.

    Raises:
        ValidationError: When null or too long.
    """
    if value is None:
        raise serializers.ValidationError({field_name: ["This field may not be null."]})
    if not isinstance(value, str):
        raise serializers.ValidationError({field_name: ["This field must be a string."]})
    trimmed = value.strip()
    if not allow_blank and not trimmed:
        raise serializers.ValidationError({field_name: ["This field may not be blank."]})
    if len(trimmed) > max_length:
        raise serializers.ValidationError(
            {field_name: [f"Ensure this field has no more than {max_length} characters."]},
        )
    return trimmed


def _parse_expected_version(value: Any) -> int | None:
    """Parse optional expected_version integers.

    Args:
        value: Raw JSON value.

    Returns:
        Parsed integer or None when omitted.

    Raises:
        ValidationError: When null or not an integer >= 1.
    """
    if value is None:
        raise serializers.ValidationError(
            {"expected_version": ["This field may not be null."]},
        )
    if not isinstance(value, int) or isinstance(value, bool):
        raise serializers.ValidationError(
            {"expected_version": ["This field must be an integer."]},
        )
    if value < 1:
        raise serializers.ValidationError(
            {"expected_version": ["Ensure this value is greater than or equal to 1."]},
        )
    return value


INVALID_CHOICE_MESSAGE = "Must be one of the allowed choices."


def _reject_boolean_expected_version(payload: dict[str, Any]) -> None:
    """Reject JSON booleans before DRF IntegerField coerces them to integers.

    Args:
        payload: Raw incoming JSON object.

    Raises:
        ValidationError: When expected_version is a boolean.
    """
    if "expected_version" in payload and isinstance(payload["expected_version"], bool):
        raise serializers.ValidationError(
            {"expected_version": ["This field must be an integer."]},
        )


class CreateCaseSerializer(serializers.Serializer):
    """Validate POST /api/cases/ allowlisted creation payloads."""

    patient_ref = serializers.CharField(max_length=64, allow_null=False)
    title = serializers.CharField(max_length=200, allow_null=False)
    created_by = serializers.CharField(max_length=120, allow_null=False)
    summary = serializers.CharField(
        max_length=MAX_SUMMARY_LENGTH,
        required=False,
        allow_blank=True,
        default="",
        allow_null=False,
    )
    priority = serializers.ChoiceField(
        choices=CasePriority.choices,
        required=False,
        default=CasePriority.MEDIUM,
        allow_null=False,
        error_messages={"invalid_choice": INVALID_CHOICE_MESSAGE},
    )
    assigned_to = serializers.CharField(
        max_length=120,
        required=False,
        allow_blank=True,
        default="",
        allow_null=False,
    )

    def to_internal_value(self, raw_payload: Any) -> dict[str, Any]:
        """Enforce key allowlist prior to DRF field-level parsing.

        Args:
            raw_payload: Unvalidated incoming request body.

        Returns:
            Parsed dictionary of allowlisted fields.
        """
        if not isinstance(raw_payload, dict):
            raise serializers.ValidationError("The request payload must be a JSON object.")
        _reject_unknown_keys(payload=raw_payload, allowed_fields=CREATE_ALLOWED_FIELDS)
        return super().to_internal_value(raw_payload)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Apply trimming and length rules.

        Args:
            attrs: Parsed field attributes.

        Returns:
            Validated attributes ready for CreateCaseInput construction.
        """
        attrs["patient_ref"] = _require_non_blank_string(
            field_name="patient_ref",
            value=attrs.get("patient_ref"),
            max_length=64,
        )
        attrs["title"] = _require_non_blank_string(
            field_name="title",
            value=attrs.get("title"),
            max_length=200,
        )
        attrs["created_by"] = _require_non_blank_string(
            field_name="created_by",
            value=attrs.get("created_by"),
            max_length=120,
        )
        summary_value = attrs.get("summary", "")
        attrs["summary"] = _optional_trimmed_string(
            field_name="summary",
            value=summary_value,
            max_length=MAX_SUMMARY_LENGTH,
            allow_blank=True,
        )
        assigned_value = attrs.get("assigned_to", "")
        attrs["assigned_to"] = _optional_trimmed_string(
            field_name="assigned_to",
            value=assigned_value,
            max_length=120,
            allow_blank=True,
        )
        return attrs


class UpdateCaseSerializer(serializers.Serializer):
    """Validate PATCH /api/cases/{id}/ allowlisted metadata updates."""

    title = serializers.CharField(max_length=200, required=False, allow_null=False)
    summary = serializers.CharField(
        max_length=MAX_SUMMARY_LENGTH,
        required=False,
        allow_blank=True,
        allow_null=False,
    )
    priority = serializers.ChoiceField(
        choices=CasePriority.choices,
        required=False,
        allow_null=False,
        error_messages={"invalid_choice": INVALID_CHOICE_MESSAGE},
    )
    assigned_to = serializers.CharField(
        max_length=120,
        required=False,
        allow_blank=True,
        allow_null=False,
    )
    expected_version = serializers.IntegerField(required=False, min_value=1, allow_null=False)

    def to_internal_value(self, raw_payload: Any) -> dict[str, Any]:
        """Enforce key allowlist and reject boolean versions before field parsing.

        Args:
            raw_payload: Unvalidated incoming PATCH payload.

        Returns:
            Parsed dictionary of allowlisted fields.
        """
        if not isinstance(raw_payload, dict):
            raise serializers.ValidationError("The request payload must be a JSON object.")
        _reject_unknown_keys(
            payload=raw_payload,
            allowed_fields=UPDATE_ALLOWED_FIELDS,
            patch_patient_ref_error=True,
        )
        _reject_boolean_expected_version(raw_payload)
        return super().to_internal_value(raw_payload)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Apply trimming for provided PATCH fields.

        Args:
            attrs: Parsed field attributes.

        Returns:
            Validated attributes including only provided keys.
        """
        initial = self.initial_data
        if "title" in initial:
            attrs["title"] = _require_non_blank_string(
                field_name="title",
                value=attrs.get("title"),
                max_length=200,
            )
        if "summary" in initial:
            attrs["summary"] = _optional_trimmed_string(
                field_name="summary",
                value=attrs.get("summary"),
                max_length=MAX_SUMMARY_LENGTH,
                allow_blank=True,
            )
        if "assigned_to" in initial:
            attrs["assigned_to"] = _optional_trimmed_string(
                field_name="assigned_to",
                value=attrs.get("assigned_to"),
                max_length=120,
                allow_blank=True,
            )
        if "expected_version" in initial:
            attrs["expected_version"] = _parse_expected_version(attrs.get("expected_version"))
        return attrs


class TransitionCaseSerializer(serializers.Serializer):
    """Validate POST /api/cases/{id}/transitions/ workflow payloads."""

    to_status = serializers.ChoiceField(
        choices=CaseStatus.choices,
        allow_null=False,
        error_messages={"invalid_choice": INVALID_CHOICE_MESSAGE},
    )
    actor = serializers.CharField(max_length=120, allow_null=False)
    note = serializers.CharField(
        max_length=MAX_NOTE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
        allow_null=False,
    )
    expected_version = serializers.IntegerField(required=False, min_value=1, allow_null=False)

    def to_internal_value(self, raw_payload: Any) -> dict[str, Any]:
        """Enforce key allowlist and reject boolean versions before field parsing.

        Args:
            raw_payload: Unvalidated incoming transition payload.

        Returns:
            Parsed dictionary of allowlisted fields.
        """
        if not isinstance(raw_payload, dict):
            raise serializers.ValidationError("The request payload must be a JSON object.")
        _reject_unknown_keys(payload=raw_payload, allowed_fields=TRANSITION_ALLOWED_FIELDS)
        _reject_boolean_expected_version(raw_payload)
        return super().to_internal_value(raw_payload)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Apply trimming for transition payloads.

        Args:
            attrs: Parsed field attributes.

        Returns:
            Validated transition attributes.
        """
        initial = self.initial_data
        attrs["actor"] = _require_non_blank_string(
            field_name="actor",
            value=attrs.get("actor"),
            max_length=120,
        )
        note_value = attrs.get("note", "")
        attrs["note"] = _optional_trimmed_string(
            field_name="note",
            value=note_value,
            max_length=MAX_NOTE_LENGTH,
            allow_blank=True,
        )
        if "expected_version" in initial:
            attrs["expected_version"] = _parse_expected_version(attrs.get("expected_version"))
        return attrs


class CaseTransitionSerializer(serializers.ModelSerializer):
    """Serialize immutable workflow history entries."""

    class Meta:
        """Model fields exposed on transition timeline responses."""

        model = CaseTransition
        fields = (
            "id",
            "sequence",
            "from_status",
            "to_status",
            "actor",
            "note",
            "created_at",
        )
        read_only_fields = fields


class CaseSummarySerializer(serializers.ModelSerializer):
    """Serialize list views without embedding transition history."""

    class Meta:
        """Model fields exposed on paginated case lists."""

        model = Case
        fields = (
            "id",
            "case_number",
            "patient_ref",
            "title",
            "summary",
            "priority",
            "status",
            "version",
            "created_by",
            "assigned_to",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class CaseDetailSerializer(serializers.ModelSerializer):
    """Serialize a single case with workflow helpers and full history."""

    is_editable = serializers.SerializerMethodField()
    allowed_next_statuses = serializers.SerializerMethodField()
    transitions = CaseTransitionSerializer(many=True, read_only=True)

    class Meta:
        """Model fields and computed workflow metadata for detail responses."""

        model = Case
        fields = (
            "id",
            "case_number",
            "patient_ref",
            "title",
            "summary",
            "priority",
            "status",
            "version",
            "created_by",
            "assigned_to",
            "created_at",
            "updated_at",
            "is_editable",
            "allowed_next_statuses",
            "transitions",
        )
        read_only_fields = fields

    def get_is_editable(self, case: Case) -> bool:
        """Return whether metadata edits are currently permitted.

        Args:
            case: Case instance being serialized.

        Returns:
            True when status is DRAFT or REJECTED.
        """
        return is_case_editable(case.status)

    def get_allowed_next_statuses(self, case: Case) -> list[str]:
        """Return allowed workflow targets from the current status.

        Args:
            case: Case instance being serialized.

        Returns:
            List of next status string values.
        """
        return get_allowed_next_statuses(case.status)