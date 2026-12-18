"""HTTP API integration tests for clinical case endpoints."""

from __future__ import annotations

import json
import uuid

import pytest
from rest_framework import status

from cases.models import Case, CasePriority, CaseStatus

_CREATE_PAYLOAD = {
    "patient_ref": "SYNTH-PAT-API-001",
    "title": "API workflow case",
    "created_by": "api.tester",
    "summary": "API integration summary",
    "priority": CasePriority.MEDIUM,
    "assigned_to": "assignee.api",
}


def _detail_url(case_id: uuid.UUID) -> str:
    """Return the detail URL for a case identifier."""
    return f"/api/cases/{case_id}/"


def _transition_url(case_id: uuid.UUID) -> str:
    """Return the transitions URL for a case identifier."""
    return f"/api/cases/{case_id}/transitions/"


@pytest.mark.django_db
def test_post_cases_creates_draft_case_with_workflow_metadata(api_client) -> None:
    """POST creates a case and returns detail fields including transition history."""
    before = Case.objects.count()
    response = api_client.post("/api/cases/", _CREATE_PAYLOAD, format="json")
    assert response.status_code == status.HTTP_201_CREATED
    assert Case.objects.count() == before + 1
    body = response.json()
    assert body["status"] == CaseStatus.DRAFT
    assert body["is_editable"] is True
    assert body["allowed_next_statuses"] == ["IN_REVIEW"]
    assert len(body["transitions"]) == 1


@pytest.mark.django_db
def test_get_cases_returns_paginated_summaries_without_embedded_transitions(
    api_client,
    thirty_cases,
) -> None:
    """List responses use the pagination envelope and omit transition history."""
    response = api_client.get("/api/cases/?page_size=25&page=1")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    assert payload["count"] >= 30
    assert payload["page"] == 1
    assert "results" in payload
    assert payload["results"]
    assert "transitions" not in payload["results"][0]


@pytest.mark.django_db
def test_cases_http_workflow_end_to_end(api_client) -> None:
    """API supports create, edit, submit, reject, resubmit, approve, and complete."""
    create_response = api_client.post("/api/cases/", _CREATE_PAYLOAD, format="json")
    case_id = create_response.json()["id"]
    version = create_response.json()["version"]

    patch_draft = api_client.patch(
        _detail_url(uuid.UUID(case_id)),
        {"title": "Edited title", "expected_version": version},
        format="json",
    )
    assert patch_draft.status_code == status.HTTP_200_OK
    version = patch_draft.json()["version"]

    submit = api_client.post(
        _transition_url(uuid.UUID(case_id)),
        {
            "to_status": "IN_REVIEW",
            "actor": "api.tester",
            "note": "Submit",
            "expected_version": version,
        },
        format="json",
    )
    assert submit.status_code == status.HTTP_200_OK
    version = submit.json()["version"]

    reject_without_note = api_client.post(
        _transition_url(uuid.UUID(case_id)),
        {"to_status": "REJECTED", "actor": "api.tester", "expected_version": version},
        format="json",
    )
    assert reject_without_note.status_code == status.HTTP_400_BAD_REQUEST
    assert reject_without_note.json()["error_code"] == "REJECTION_NOTE_REQUIRED"

    reject_with_note = api_client.post(
        _transition_url(uuid.UUID(case_id)),
        {
            "to_status": "REJECTED",
            "actor": "api.tester",
            "note": "Needs fixes",
            "expected_version": version,
        },
        format="json",
    )
    assert reject_with_note.status_code == status.HTTP_200_OK
    version = reject_with_note.json()["version"]

    patch_rejected = api_client.patch(
        _detail_url(uuid.UUID(case_id)),
        {"summary": "Fixed summary", "expected_version": version},
        format="json",
    )
    assert patch_rejected.status_code == status.HTTP_200_OK
    version = patch_rejected.json()["version"]

    resubmit = api_client.post(
        _transition_url(uuid.UUID(case_id)),
        {
            "to_status": "IN_REVIEW",
            "actor": "api.tester",
            "note": "Resubmit",
            "expected_version": version,
        },
        format="json",
    )
    assert resubmit.status_code == status.HTTP_200_OK
    version = resubmit.json()["version"]

    approve = api_client.post(
        _transition_url(uuid.UUID(case_id)),
        {
            "to_status": "APPROVED",
            "actor": "api.tester",
            "note": "Approve",
            "expected_version": version,
        },
        format="json",
    )
    assert approve.status_code == status.HTTP_200_OK
    version = approve.json()["version"]

    complete = api_client.post(
        _transition_url(uuid.UUID(case_id)),
        {
            "to_status": "COMPLETED",
            "actor": "api.tester",
            "note": "Done",
            "expected_version": version,
        },
        format="json",
    )
    assert complete.status_code == status.HTTP_200_OK

    blocked_after_complete = api_client.post(
        _transition_url(uuid.UUID(case_id)),
        {
            "to_status": "IN_REVIEW",
            "actor": "api.tester",
            "note": "Illegal",
            "expected_version": complete.json()["version"],
        },
        format="json",
    )
    assert blocked_after_complete.status_code == status.HTTP_409_CONFLICT
    assert blocked_after_complete.json()["error_code"] == "INVALID_TRANSITION"


@pytest.mark.parametrize(
    "locked_status",
    [CaseStatus.IN_REVIEW, CaseStatus.APPROVED, CaseStatus.COMPLETED],
)
@pytest.mark.django_db
def test_patch_cases_returns_case_not_editable_in_locked_statuses(
    api_client,
    sample_case_factory,
    locked_status: CaseStatus,
) -> None:
    """PATCH is rejected with ``CASE_NOT_EDITABLE`` outside draft and rejected."""
    case = sample_case_factory(status=locked_status)
    response = api_client.patch(
        _detail_url(case.id),
        {"title": "Blocked", "expected_version": case.version},
        format="json",
    )
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json()["error_code"] == "CASE_NOT_EDITABLE"


@pytest.mark.django_db
def test_post_cases_with_status_completed_returns_status_read_only_and_creates_nothing(
    api_client,
) -> None:
    """Creation rejects client-supplied workflow status."""
    before = Case.objects.count()
    payload = dict(_CREATE_PAYLOAD)
    payload["status"] = CaseStatus.COMPLETED
    response = api_client.post("/api/cases/", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error_code"] == "STATUS_READ_ONLY"
    assert Case.objects.count() == before


@pytest.mark.parametrize(
    ("patch_body", "expected_error_code"),
    [
        ({"status": "APPROVED"}, "STATUS_READ_ONLY"),
        ({"patient_ref": "NEW-REF"}, "PATIENT_REF_IMMUTABLE"),
        ({"created_by": "spoofed"}, "READ_ONLY_FIELD"),
        ({}, "EMPTY_UPDATE"),
        ({"expected_version": 1}, "EMPTY_UPDATE"),
        ({"assigned_to": None}, "VALIDATION_ERROR"),
    ],
)
@pytest.mark.django_db
def test_patch_cases_enforces_allowlist_and_empty_update_rules(
    api_client,
    sample_case_factory,
    patch_body: dict[str, object],
    expected_error_code: str,
) -> None:
    """PATCH validates immutable fields, empty payloads, and null strings."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    body = dict(patch_body)
    if expected_error_code != "EMPTY_UPDATE":
        body.setdefault("expected_version", case.version)
    response = api_client.patch(_detail_url(case.id), body, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error_code"] == expected_error_code


@pytest.mark.django_db
def test_patch_cases_returns_version_conflict_without_db_mutation(
    api_client,
    sample_case_factory,
) -> None:
    """Stale ``expected_version`` on PATCH returns HTTP 409 and leaves rows unchanged."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    before = Case.objects.get(pk=case.id)
    response = api_client.patch(
        _detail_url(case.id),
        {"title": "Stale", "expected_version": before.version + 25},
        format="json",
    )
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json()["error_code"] == "VERSION_CONFLICT"
    after = Case.objects.get(pk=case.id)
    assert after.title == before.title
    assert after.version == before.version


@pytest.mark.django_db
def test_post_transitions_returns_version_conflict_without_db_mutation(
    api_client,
    sample_case_factory,
) -> None:
    """Stale ``expected_version`` on transitions returns HTTP 409 without mutation."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    before = Case.objects.get(pk=case.id)
    response = api_client.post(
        _transition_url(case.id),
        {
            "to_status": "IN_REVIEW",
            "actor": "api.tester",
            "note": "Submit",
            "expected_version": before.version + 25,
        },
        format="json",
    )
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json()["error_code"] == "VERSION_CONFLICT"
    after = Case.objects.get(pk=case.id)
    assert after.status == before.status
    assert after.version == before.version


@pytest.mark.django_db
def test_post_cases_with_malformed_json_returns_malformed_json(api_client) -> None:
    """Invalid JSON bodies return ``MALFORMED_JSON``."""
    response = api_client.post(
        "/api/cases/",
        data="{not-json",
        content_type="application/json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error_code"] == "MALFORMED_JSON"


@pytest.mark.parametrize("http_method", ["get", "patch", "post"])
@pytest.mark.django_db
def test_malformed_uuid_returns_invalid_case_id_with_json(api_client, http_method: str) -> None:
    """Malformed UUID path segments return ``INVALID_CASE_ID`` JSON errors."""
    url = (
        "/api/cases/not-a-uuid/transitions/"
        if http_method == "post"
        else "/api/cases/not-a-uuid/"
    )
    caller = getattr(api_client, http_method)
    response = (
        caller(url)
        if http_method == "get"
        else caller(
            url,
            {"title": "x"} if http_method == "patch" else {"to_status": "IN_REVIEW", "actor": "a"},
            format="json",
        )
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error_code"] == "INVALID_CASE_ID"
    assert response["Content-Type"].startswith("application/json")


@pytest.mark.parametrize(
    ("http_method", "path_suffix"),
    [
        ("get", ""),
        ("patch", ""),
        ("post", "transitions/"),
    ],
)
@pytest.mark.django_db
def test_missing_valid_uuid_returns_case_not_found_with_json(
    api_client,
    fresh_case_uuid,
    http_method: str,
    path_suffix: str,
) -> None:
    """Valid but missing UUIDs return ``CASE_NOT_FOUND`` JSON errors."""
    url = f"/api/cases/{fresh_case_uuid}/{path_suffix}"
    caller = getattr(api_client, http_method)
    kwargs = {"format": "json"} if http_method != "get" else {}
    data = (
        {"to_status": "IN_REVIEW", "actor": "api", "note": "x"}
        if http_method == "post"
        else {"title": "Missing"}
    )
    response = caller(url, data, **kwargs) if http_method != "get" else caller(url)
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["error_code"] == "CASE_NOT_FOUND"
    assert response["Content-Type"].startswith("application/json")


@pytest.mark.django_db
def test_unknown_route_returns_not_found_json(api_client) -> None:
    """Unknown API paths return JSON ``NOT_FOUND`` from the Django handler."""
    response = api_client.get("/api/nonexistent/")
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["error_code"] == "NOT_FOUND"
    assert response["Content-Type"].startswith("application/json")


@pytest.mark.django_db
def test_delete_cases_collection_returns_method_not_allowed(api_client) -> None:
    """DELETE is not supported on the cases collection."""
    response = api_client.delete("/api/cases/")
    assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    assert response.json()["error_code"] == "METHOD_NOT_ALLOWED"


@pytest.mark.django_db
def test_post_cases_with_text_plain_returns_unsupported_media_type(api_client) -> None:
    """Non-JSON POST bodies return ``UNSUPPORTED_MEDIA_TYPE``."""
    response = api_client.post(
        "/api/cases/",
        data="patient_ref=x",
        content_type="text/plain",
    )
    assert response.status_code == status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    assert response.json()["error_code"] == "UNSUPPORTED_MEDIA_TYPE"


@pytest.mark.django_db
def test_get_cases_filters_by_status_and_priority(api_client, sample_case_factory) -> None:
    """Status and priority query parameters filter list results."""
    sample_case_factory(status=CaseStatus.IN_REVIEW, priority=CasePriority.HIGH)
    status_response = api_client.get("/api/cases/?status=IN_REVIEW")
    priority_response = api_client.get("/api/cases/?priority=HIGH")
    combined_response = api_client.get("/api/cases/?status=&priority=")
    assert status_response.status_code == status.HTTP_200_OK
    assert priority_response.status_code == status.HTTP_200_OK
    assert combined_response.status_code == status.HTTP_200_OK
    assert status_response.json()["count"] >= 1
    assert priority_response.json()["count"] >= 1
    assert combined_response.json()["count"] >= 1


@pytest.mark.parametrize(
    "query_string",
    [
        "?status=BOGUS",
        "?priority=URGENT",
        "?page_size=0",
        "?page_size=101",
        "?page_size=abc",
    ],
)
@pytest.mark.django_db
def test_get_cases_invalid_filters_return_invalid_filter(api_client, query_string: str) -> None:
    """Invalid filter and page_size values return ``INVALID_FILTER``."""
    response = api_client.get(f"/api/cases/{query_string}")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["error_code"] == "INVALID_FILTER"


@pytest.mark.django_db
def test_get_cases_invalid_page_returns_invalid_page(api_client, thirty_cases) -> None:
    """Out-of-range pagination pages return ``INVALID_PAGE``."""
    response = api_client.get("/api/cases/?page=99&page_size=25")
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json()["error_code"] == "INVALID_PAGE"


@pytest.mark.django_db
def test_get_cases_pagination_links_are_relative_paths(api_client, thirty_cases) -> None:
    """Pagination ``next`` and ``previous`` links are relative API paths."""
    page_one = api_client.get("/api/cases/?page=1&page_size=25")
    page_two = api_client.get("/api/cases/?page=2&page_size=25")
    next_link = page_one.json()["next"]
    previous_link = page_two.json()["previous"]
    assert next_link.startswith("/api/cases/?")
    assert previous_link.startswith("/api/cases/?")
    assert "http://" not in next_link
    assert "http://" not in previous_link


@pytest.mark.django_db
def test_post_cases_invalid_priority_does_not_echo_sentinel_string(api_client) -> None:
    """Validation errors do not echo submitted free-text choice values."""
    payload = dict(_CREATE_PAYLOAD)
    payload["priority"] = "SENTINEL_PRIORITY_API_88aa"
    response = api_client.post("/api/cases/", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "SENTINEL_PRIORITY_API_88aa" not in json.dumps(response.json())


@pytest.mark.django_db
def test_get_cases_echoes_valid_x_trace_id_header(api_client) -> None:
    """Valid ``X-Trace-Id`` request headers are echoed on responses."""
    response = api_client.get("/api/cases/", HTTP_X_TRACE_ID="trace-api-valid-1")
    assert response["X-Trace-Id"] == "trace-api-valid-1"


@pytest.mark.django_db
def test_get_cases_replaces_invalid_x_trace_id_header(api_client) -> None:
    """Invalid ``X-Trace-Id`` request headers are replaced on responses."""
    response = api_client.get("/api/cases/", HTTP_X_TRACE_ID="invalid trace header!!")
    assert response["X-Trace-Id"] != "invalid trace header!!"


@pytest.mark.django_db
def test_get_case_detail_returns_single_case(api_client, sample_case_factory) -> None:
    """GET detail returns the case payload with transitions."""
    case = sample_case_factory()
    response = api_client.get(_detail_url(case.id))
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["id"] == str(case.id)
    assert "transitions" in response.json()