"""Pure unit tests for case workflow rules, serializers, logging, and error envelopes."""

from __future__ import annotations

import json
import logging
from unittest.mock import Mock

import pytest
from django.contrib import admin
from django.http import HttpResponse
from django.test import RequestFactory
from rest_framework import status
from rest_framework.exceptions import (
    MethodNotAllowed,
    NotFound,
    ParseError,
    UnsupportedMediaType,
    ValidationError,
)

from cases.admin import CaseAdmin, CaseTransitionAdmin
from cases.exception_handler import api_exception_handler
from cases.exceptions import (
    CaseNotFoundError,
    CaseServiceError,
    EmptyUpdateError,
    InvalidTransitionError,
    ReadOnlyFieldError,
)
from cases.models import (
    MAX_NOTE_LENGTH,
    MAX_SUMMARY_LENGTH,
    Case,
    CaseStatus,
    CaseTransition,
)
from cases.serializers import (
    INVALID_CHOICE_MESSAGE,
    CreateCaseSerializer,
    TransitionCaseSerializer,
    UpdateCaseSerializer,
)
from cases.services import ALLOWED_TRANSITIONS, get_allowed_next_statuses, is_case_editable
from config.logging import (
    RequestTraceMiddleware,
    redact_sensitive_fields,
)


@pytest.mark.parametrize(
    ("from_status", "expected_targets"),
    [
        (CaseStatus.DRAFT, (CaseStatus.IN_REVIEW,)),
        (CaseStatus.IN_REVIEW, (CaseStatus.APPROVED, CaseStatus.REJECTED)),
        (CaseStatus.REJECTED, (CaseStatus.IN_REVIEW,)),
        (CaseStatus.APPROVED, (CaseStatus.COMPLETED,)),
        (CaseStatus.COMPLETED, ()),
    ],
)
def test_allowed_transitions_maps_each_status_to_expected_targets(
    from_status: CaseStatus,
    expected_targets: tuple[CaseStatus, ...],
) -> None:
    """``ALLOWED_TRANSITIONS`` lists only the documented workflow edges per status."""
    assert ALLOWED_TRANSITIONS[from_status] == expected_targets


@pytest.mark.parametrize(
    ("status_value", "expected"),
    [
        ("DRAFT", ["IN_REVIEW"]),
        ("IN_REVIEW", ["APPROVED", "REJECTED"]),
        ("REJECTED", ["IN_REVIEW"]),
        ("APPROVED", ["COMPLETED"]),
        ("COMPLETED", []),
    ],
)
def test_get_allowed_next_statuses_returns_string_targets(
    status_value: str,
    expected: list[str],
) -> None:
    """``get_allowed_next_statuses`` exposes allowed targets as string values."""
    assert get_allowed_next_statuses(status_value) == expected


@pytest.mark.parametrize(
    ("status_value", "expected_editable"),
    [
        ("DRAFT", True),
        ("IN_REVIEW", False),
        ("REJECTED", True),
        ("APPROVED", False),
        ("COMPLETED", False),
    ],
)
def test_is_case_editable_matches_draft_and_rejected_only(
    status_value: str,
    expected_editable: bool,
) -> None:
    """Metadata edits are permitted only in ``DRAFT`` and ``REJECTED``."""
    assert is_case_editable(status_value) is expected_editable


def test_create_case_serializer_rejects_unknown_field_typo() -> None:
    """Unrecognized keys return ``UNKNOWN_FIELD``."""
    serializer = CreateCaseSerializer(
        data={
            "patient_ref": "SYNTH-PAT-UNIT",
            "title": "Unit title",
            "created_by": "unit.actor",
            "titel": "typo",
        },
    )
    with pytest.raises(ReadOnlyFieldError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert exc_info.value.error_code == "UNKNOWN_FIELD"


@pytest.mark.parametrize(
    "payload",
    [
        {
            "patient_ref": "SYNTH-PAT-UNIT",
            "title": "Unit title",
            "created_by": "unit.actor",
            "titel": "x",
            "status": "APPROVED",
        },
        {
            "status": "APPROVED",
            "patient_ref": "SYNTH-PAT-UNIT",
            "title": "Unit title",
            "created_by": "unit.actor",
            "titel": "x",
        },
    ],
)
def test_create_case_serializer_status_read_only_beats_unknown_field(payload: dict) -> None:
    """``STATUS_READ_ONLY`` wins over ``UNKNOWN_FIELD`` regardless of key order."""
    serializer = CreateCaseSerializer(data=payload)
    with pytest.raises(ReadOnlyFieldError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert exc_info.value.error_code == "STATUS_READ_ONLY"


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("patient_ref", 123),
        ("title", True),
        ("created_by", 456),
    ],
)
def test_create_case_serializer_rejects_non_string_json_types(
    field_name: str,
    bad_value: object,
) -> None:
    """Numeric and boolean JSON values are not coerced into strings."""
    payload = {
        "patient_ref": "SYNTH-PAT-UNIT",
        "title": "Unit title",
        "created_by": "unit.actor",
    }
    payload[field_name] = bad_value
    serializer = CreateCaseSerializer(data=payload)
    assert serializer.is_valid() is False
    response = api_exception_handler(
        ValidationError(serializer.errors),
        context={},
    )
    assert response is not None
    assert response.data["error_code"] == "VALIDATION_ERROR"


def test_update_case_serializer_rejects_string_expected_version() -> None:
    """String ``expected_version`` values are not coerced to integers."""
    serializer = UpdateCaseSerializer(
        data={"title": "Updated", "expected_version": "1"},
        partial=True,
    )
    assert serializer.is_valid() is False
    response = api_exception_handler(
        ValidationError(serializer.errors),
        context={},
    )
    assert response is not None
    assert response.data["error_code"] == "VALIDATION_ERROR"
    assert "expected_version" in response.data["fields"]


def test_redact_sensitive_fields_scrubs_nested_structures() -> None:
    """Sensitive keys nested in dicts and lists are removed recursively."""
    event = {
        "case_id": "id-1",
        "context": {
            "patient_ref": "SYNTH-NESTED",
            "meta": {"note": "nested note", "safe": "ok"},
        },
        "items": [{"summary": "list summary"}, {"version": 1}],
    }
    redacted = redact_sensitive_fields(logging.getLogger(__name__), "info", event)
    assert "patient_ref" not in redacted["context"]
    assert "note" not in redacted["context"]["meta"]
    assert redacted["context"]["meta"]["safe"] == "ok"
    assert "summary" not in redacted["items"][0]
    assert redacted["items"][1]["version"] == 1


def test_create_case_serializer_rejects_status_with_status_read_only() -> None:
    """POST payloads cannot set workflow status at creation time."""
    serializer = CreateCaseSerializer(
        data={
            "patient_ref": "SYNTH-PAT-UNIT",
            "title": "Unit title",
            "created_by": "unit.actor",
            "status": "COMPLETED",
        },
    )
    with pytest.raises(ReadOnlyFieldError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert exc_info.value.error_code == "STATUS_READ_ONLY"


def test_create_case_serializer_trims_required_string_fields() -> None:
    """Required string fields are stripped before validation succeeds."""
    serializer = CreateCaseSerializer(
        data={
            "patient_ref": "  SYNTH-PAT-TRIM  ",
            "title": "  Title value  ",
            "created_by": "  creator  ",
        },
    )
    assert serializer.is_valid() is True
    assert serializer.validated_data["patient_ref"] == "SYNTH-PAT-TRIM"
    assert serializer.validated_data["title"] == "Title value"
    assert serializer.validated_data["created_by"] == "creator"


@pytest.mark.parametrize(
    "field_name",
    ["patient_ref", "title", "created_by"],
)
def test_create_case_serializer_rejects_blank_required_strings(field_name: str) -> None:
    """Blank required strings fail validation after trimming."""
    payload = {
        "patient_ref": "SYNTH-PAT-UNIT",
        "title": "Unit title",
        "created_by": "unit.actor",
    }
    payload[field_name] = "   "
    serializer = CreateCaseSerializer(data=payload)
    assert serializer.is_valid() is False
    assert serializer.errors[field_name]


@pytest.mark.parametrize(
    "field_name",
    ["patient_ref", "title", "created_by", "summary", "assigned_to"],
)
def test_create_case_serializer_rejects_null_string_fields(field_name: str) -> None:
    """JSON null on string fields is rejected."""
    payload = {
        "patient_ref": "SYNTH-PAT-UNIT",
        "title": "Unit title",
        "created_by": "unit.actor",
    }
    payload[field_name] = None
    serializer = CreateCaseSerializer(data=payload)
    assert serializer.is_valid() is False
    assert serializer.errors[field_name]


def test_create_case_serializer_enforces_max_summary_length_boundary() -> None:
    """Summary length is validated at ``MAX_SUMMARY_LENGTH`` characters."""
    within = "a" * MAX_SUMMARY_LENGTH
    over = "a" * (MAX_SUMMARY_LENGTH + 1)
    within_serializer = CreateCaseSerializer(
        data={
            "patient_ref": "SYNTH-PAT-UNIT",
            "title": "Title",
            "created_by": "creator",
            "summary": within,
        },
    )
    over_serializer = CreateCaseSerializer(
        data={
            "patient_ref": "SYNTH-PAT-UNIT",
            "title": "Title",
            "created_by": "creator",
            "summary": over,
        },
    )
    assert within_serializer.is_valid() is True
    assert over_serializer.is_valid() is False


def test_update_case_serializer_rejects_status_read_only() -> None:
    """PATCH cannot include workflow status."""
    serializer = UpdateCaseSerializer(data={"status": "APPROVED"}, partial=True)
    with pytest.raises(ReadOnlyFieldError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert exc_info.value.error_code == "STATUS_READ_ONLY"


def test_update_case_serializer_rejects_patient_ref_immutable() -> None:
    """PATCH cannot change ``patient_ref`` after creation."""
    serializer = UpdateCaseSerializer(data={"patient_ref": "NEW-REF"}, partial=True)
    with pytest.raises(ReadOnlyFieldError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert exc_info.value.error_code == "PATIENT_REF_IMMUTABLE"


def test_update_case_serializer_rejects_created_by_read_only_field() -> None:
    """PATCH rejects server-owned audit fields."""
    serializer = UpdateCaseSerializer(data={"created_by": "spoofed"}, partial=True)
    with pytest.raises(ReadOnlyFieldError) as exc_info:
        serializer.is_valid(raise_exception=True)
    assert exc_info.value.error_code == "READ_ONLY_FIELD"


@pytest.mark.parametrize("expected_version", [True, False])
def test_update_case_serializer_rejects_boolean_expected_version(expected_version: bool) -> None:
    """JSON booleans are not coerced into ``expected_version`` integers."""
    serializer = UpdateCaseSerializer(
        data={"title": "Updated", "expected_version": expected_version},
        partial=True,
    )
    assert serializer.is_valid() is False
    assert serializer.errors["expected_version"]


@pytest.mark.parametrize("expected_version", [True, False])
def test_transition_case_serializer_rejects_boolean_expected_version(
    expected_version: bool,
) -> None:
    """Transition payloads reject boolean ``expected_version`` values."""
    serializer = TransitionCaseSerializer(
        data={
            "to_status": "IN_REVIEW",
            "actor": "actor",
            "expected_version": expected_version,
        },
    )
    assert serializer.is_valid() is False
    assert serializer.errors["expected_version"]


def test_transition_case_serializer_enforces_max_note_length_boundary() -> None:
    """Transition notes cannot exceed ``MAX_NOTE_LENGTH``."""
    within = "n" * MAX_NOTE_LENGTH
    over = "n" * (MAX_NOTE_LENGTH + 1)
    within_serializer = TransitionCaseSerializer(
        data={"to_status": "IN_REVIEW", "actor": "actor", "note": within},
    )
    over_serializer = TransitionCaseSerializer(
        data={"to_status": "IN_REVIEW", "actor": "actor", "note": over},
    )
    assert within_serializer.is_valid() is True
    assert over_serializer.is_valid() is False


@pytest.mark.parametrize(
    ("serializer_cls", "payload"),
    [
        (
            CreateCaseSerializer,
            {
                "patient_ref": "SYNTH-PAT-UNIT",
                "title": "Title",
                "created_by": "creator",
                "priority": "SENTINEL_PRIORITY_XYZ",
            },
        ),
        (
            UpdateCaseSerializer,
            {"priority": "SENTINEL_PRIORITY_XYZ"},
        ),
        (
            TransitionCaseSerializer,
            {"to_status": "SENTINEL_STATUS_XYZ", "actor": "actor"},
        ),
    ],
)
def test_choice_field_errors_never_echo_submitted_input(
    serializer_cls: type,
    payload: dict[str, str],
) -> None:
    """Invalid choice values return generic messages without echoing user input."""
    kwargs = {"partial": True} if serializer_cls is UpdateCaseSerializer else {}
    serializer = serializer_cls(data=payload, **kwargs)
    assert serializer.is_valid() is False
    serialized_errors = json.dumps(serializer.errors)
    assert "SENTINEL_PRIORITY_XYZ" not in serialized_errors
    assert "SENTINEL_STATUS_XYZ" not in serialized_errors
    assert INVALID_CHOICE_MESSAGE in serialized_errors


@pytest.mark.parametrize(
    ("raw_key", "raw_value"),
    [
        ("title", "secret title"),
        ("summary", "secret summary"),
        ("note", "secret note"),
        ("patient_ref", "SYNTH-SECRET"),
        ("actor", "secret actor"),
        ("created_by", "secret creator"),
        ("assigned_to", "secret assignee"),
        ("body", "secret body"),
        ("payload", {"nested": "secret"}),
        ("Note", "mixed case note"),
        ("Actor", "mixed case actor"),
        ("Patient_Ref", "mixed case patient"),
    ],
)
def test_redact_sensitive_fields_strips_sensitive_keys(raw_key: str, raw_value: object) -> None:
    """Log processor removes PHI-related keys using case-insensitive matching."""
    event = {
        "case_id": "id-1",
        "case_number": "CASE-000010",
        "from_status": "DRAFT",
        "to_status": "IN_REVIEW",
        "version": 2,
        "sequence": 2,
        "error_code": "NONE",
        raw_key: raw_value,
    }
    redacted = redact_sensitive_fields(logging.getLogger(__name__), "info", event)
    assert raw_key not in redacted
    assert redacted["case_id"] == "id-1"
    assert redacted["case_number"] == "CASE-000010"
    assert redacted["from_status"] == "DRAFT"
    assert redacted["to_status"] == "IN_REVIEW"
    assert redacted["version"] == 2
    assert redacted["sequence"] == 2
    assert redacted["error_code"] == "NONE"


def test_request_trace_middleware_accepts_valid_x_trace_id_header() -> None:
    """Valid inbound trace identifiers are echoed on the response."""
    factory = RequestFactory()
    request = factory.get("/api/health/", HTTP_X_TRACE_ID="trace-valid-01")

    middleware = RequestTraceMiddleware(lambda _req: HttpResponse())
    response = middleware(request)
    assert response["X-Trace-Id"] == "trace-valid-01"


def test_request_trace_middleware_replaces_invalid_x_trace_id_header() -> None:
    """Invalid or oversized trace headers are replaced with a generated identifier."""
    factory = RequestFactory()
    request = factory.get("/api/health/", HTTP_X_TRACE_ID="invalid trace with spaces!!!!")

    middleware = RequestTraceMiddleware(lambda _req: HttpResponse())
    response = middleware(request)
    assert response["X-Trace-Id"] != "invalid trace with spaces!!!!"
    assert len(response["X-Trace-Id"]) == 12


def test_request_trace_middleware_replaces_oversized_x_trace_id_header() -> None:
    """Trace identifiers longer than 64 characters are rejected."""
    factory = RequestFactory()
    oversized = "a" * 65
    request = factory.get("/api/health/", HTTP_X_TRACE_ID=oversized)
    middleware = RequestTraceMiddleware(lambda _req: HttpResponse())
    response = middleware(request)
    assert response["X-Trace-Id"] != oversized


def test_api_exception_handler_normalizes_case_service_error() -> None:
    """Domain service errors map to stable JSON envelopes."""
    response = api_exception_handler(InvalidTransitionError(), context={})
    assert response is not None
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data == {
        "error_code": "INVALID_TRANSITION",
        "detail": "The requested status transition is not allowed.",
    }


def test_api_exception_handler_normalizes_parse_error() -> None:
    """Malformed JSON bodies return ``MALFORMED_JSON``."""
    response = api_exception_handler(ParseError(), context={})
    assert response is not None
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error_code"] == "MALFORMED_JSON"


def test_api_exception_handler_normalizes_validation_error() -> None:
    """DRF validation errors include sanitized field messages."""
    response = api_exception_handler(
        ValidationError({"title": ["This field may not be blank."]}),
        context={},
    )
    assert response is not None
    assert response.data["error_code"] == "VALIDATION_ERROR"
    assert response.data["fields"]["title"] == ["This field may not be blank."]


def test_api_exception_handler_maps_generic_not_found_to_not_found() -> None:
    """Generic DRF ``NotFound`` responses use ``NOT_FOUND``."""
    response = api_exception_handler(NotFound("Missing resource"), context={})
    assert response is not None
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data["error_code"] == "NOT_FOUND"


def test_api_exception_handler_maps_invalid_pagination_page_to_invalid_page() -> None:
    """Paginator page errors are distinguished as ``INVALID_PAGE``."""
    response = api_exception_handler(NotFound("Invalid page."), context={})
    assert response is not None
    assert response.data["error_code"] == "INVALID_PAGE"


def test_api_exception_handler_normalizes_http404() -> None:
    """Django ``Http404`` is normalized like DRF not-found errors."""
    from django.http import Http404

    response = api_exception_handler(Http404(), context={})
    assert response is not None
    assert response.data["error_code"] == "NOT_FOUND"


def test_api_exception_handler_normalizes_method_not_allowed() -> None:
    """Unsupported HTTP verbs return ``METHOD_NOT_ALLOWED``."""
    response = api_exception_handler(MethodNotAllowed("DELETE"), context={})
    assert response is not None
    assert response.data["error_code"] == "METHOD_NOT_ALLOWED"


def test_api_exception_handler_normalizes_unsupported_media_type() -> None:
    """Non-JSON content types return ``UNSUPPORTED_MEDIA_TYPE``."""
    response = api_exception_handler(UnsupportedMediaType("text/plain"), context={})
    assert response is not None
    assert response.data["error_code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_api_exception_handler_masks_unhandled_runtime_error() -> None:
    """Unexpected exceptions return HTTP 500 without leaking exception text."""
    response = api_exception_handler(RuntimeError("secret internal failure"), context={})
    assert response is not None
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.data["error_code"] == "INTERNAL_SERVER_ERROR"
    assert "secret" not in json.dumps(response.data)


@pytest.mark.parametrize(
    ("admin_cls", "model"),
    [
        (CaseAdmin, Case),
        (CaseTransitionAdmin, CaseTransition),
    ],
)
def test_read_only_model_admin_disallows_mutations(admin_cls: type, model: type) -> None:
    """Django admin registrations cannot create, edit, or delete rows."""
    model_admin = admin_cls(model, admin.site)
    request = Mock()
    assert model_admin.has_add_permission(request) is False
    assert model_admin.has_change_permission(request) is False
    assert model_admin.has_delete_permission(request) is False


def test_empty_update_error_is_case_service_error_with_expected_metadata() -> None:
    """``EmptyUpdateError`` exposes API-facing metadata for PATCH guards."""
    error = EmptyUpdateError()
    assert isinstance(error, CaseServiceError)
    assert error.error_code == "EMPTY_UPDATE"
    assert error.http_status == 400


def test_case_not_found_error_is_case_service_error_with_expected_metadata() -> None:
    """``CaseNotFoundError`` maps to HTTP 404."""
    error = CaseNotFoundError()
    assert error.error_code == "CASE_NOT_FOUND"
    assert error.http_status == 404