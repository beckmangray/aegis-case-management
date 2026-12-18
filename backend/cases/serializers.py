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

READ_ONLY_SERVER_FIELDS = frozenset(
    {"id", "case_number", "version", "created_by", "created_at", "updated_at"},
)

STRING_PAYLOAD_FIELDS = frozenset(
    {
        "patient_ref",
        "title",
        "created_by",
        "summary",
        "priority",
        "assigned_to",
        "to_status",
        "actor",
        "note",
    },
)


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
    disallowed = {key for key in payload if key not in allowed_fields}
    if not disallowed:
        return
    if "status" in disallowed:
        raise ReadOnlyFieldError(
            error_code="STATUS_READ_ONLY",
            detail="The status field cannot be changed through this endpoint.",
        )
    if patch_patient_ref_error and "patient_ref" in disallowed:
        raise ReadOnlyFieldError(
            error_code="PATIENT_REF_IMMUTABLE",
            detail="The patient_ref field cannot be changed after creation.",
        )
    if disallowed & READ_ONLY_SERVER_FIELDS or (
        not patch_patient_ref_error and "patient_ref" in disallowed
    ):
        raise ReadOnlyFieldError(
            error_code="READ_ONLY_FIELD",
            detail="One or more submitted fields are read-only.",
        )
    raise ReadOnlyFieldError(
        error_code="UNKNOWN_FIELD",
        detail="One or more submitted fields are not recognized.",
    )


def _reject_invalid_json_types(raw_payload: dict[str, Any]) -> None:
    """Reject wrong JSON value types before DRF fields coerce them.

    Args:
        raw_payload: Unvalidated incoming JSON object.

    Raises:
        ValidationError: When a field has an incompatible JSON type.
    """
    for field_name in STRING_PAYLOAD_FIELDS:
        if field_name not in raw_payload:
            continue
        value = raw_payload[field_name]
        if value is not None and not isinstance(value, str):
            raise serializers.ValidationError(
                {field_name: ["This field must be a string."]},
            )
    if "expected_version" in raw_payload:
        value = raw_payload["expected_version"]
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise serializers.ValidationError(
                {"expected_version": ["This field must be an integer."]},
            )


def _trim_string(value: str) -> str:
    """Return a whitespace-trimmed string value.

    Args:
        value: Validated string value from DRF field parsing.

    Returns:
        Trimmed string.
    """
    return value.strip()


INVALID_CHOICE_MESSAGE = "Must be one of the allowed choices."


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
        _reject_invalid_json_types(raw_payload)
        return super().to_internal_value(raw_payload)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Apply trimming rules to validated string fields.

        Args:
            attrs: Parsed field attributes.

        Returns:
            Validated attributes ready for CreateCaseInput construction.
        """
        attrs["patient_ref"] = _trim_string(attrs["patient_ref"])
        attrs["title"] = _trim_string(attrs["title"])
        attrs["created_by"] = _trim_string(attrs["created_by"])
        attrs["summary"] = _trim_string(attrs.get("summary", ""))
        attrs["assigned_to"] = _trim_string(attrs.get("assigned_to", ""))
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
        _reject_invalid_json_types(raw_payload)
        return super().to_internal_value(raw_payload)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Apply trimming for provided PATCH fields.

        Args:
            attrs: Parsed field attributes.

        Returns:
            Validated attributes including only provided keys.
        """
        for field_name in ("title", "summary", "assigned_to"):
            if field_name in attrs:
                attrs[field_name] = _trim_string(attrs[field_name])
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
        _reject_invalid_json_types(raw_payload)
        return super().to_internal_value(raw_payload)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Apply trimming for transition payloads.

        Args:
            attrs: Parsed field attributes.

        Returns:
            Validated transition attributes.
        """
        attrs["actor"] = _trim_string(attrs["actor"])
        attrs["note"] = _trim_string(attrs.get("note", ""))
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