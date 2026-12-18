"""Workflow engine for clinical case creation, edits, and transitions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from django.db import connection, transaction
from django.db.models import Max, Prefetch, prefetch_related_objects

from cases.exceptions import (
    CaseNotEditableError,
    CaseNotFoundError,
    CaseServiceError,
    EmptyUpdateError,
    InvalidTransitionError,
    RejectionNoteRequiredError,
    VersionConflictError,
)
from cases.models import (
    CASE_NUMBER_PREFIX,
    Case,
    CaseStatus,
    CaseTransition,
)

logger = structlog.get_logger()

ALLOWED_TRANSITIONS: Final[dict[CaseStatus, tuple[CaseStatus, ...]]] = {
    CaseStatus.DRAFT: (CaseStatus.IN_REVIEW,),
    CaseStatus.IN_REVIEW: (CaseStatus.APPROVED, CaseStatus.REJECTED),
    CaseStatus.REJECTED: (CaseStatus.IN_REVIEW,),
    CaseStatus.APPROVED: (CaseStatus.COMPLETED,),
    CaseStatus.COMPLETED: (),
}

EDITABLE_STATUSES: frozenset[CaseStatus] = frozenset({CaseStatus.DRAFT, CaseStatus.REJECTED})


class _Unset:
    """Sentinel marking a field omitted from an update payload."""


UNSET = _Unset()


@dataclass(frozen=True, slots=True)
class CreateCaseInput:
    """Validated input for creating a new case in DRAFT status."""

    patient_ref: str
    title: str
    created_by: str
    summary: str
    priority: str
    assigned_to: str


@dataclass(frozen=True, slots=True)
class UpdateCaseInput:
    """Partial update payload with unset fields distinguished from explicit values."""

    title: str | _Unset = UNSET
    summary: str | _Unset = UNSET
    priority: str | _Unset = UNSET
    assigned_to: str | _Unset = UNSET
    expected_version: int | None = None


@dataclass(frozen=True, slots=True)
class TransitionCaseInput:
    """Workflow transition request with optional optimistic concurrency."""

    to_status: str
    actor: str
    note: str
    expected_version: int | None = None


def get_allowed_next_statuses(status: str) -> list[str]:
    """Return workflow target statuses allowed from the given status value.

    Args:
        status: Current case status string.

    Returns:
        Ordered list of allowed next status string values.
    """
    current = CaseStatus(status)
    return [next_status.value for next_status in ALLOWED_TRANSITIONS[current]]


def is_case_editable(status: str) -> bool:
    """Return whether metadata edits are permitted for the given status.

    Args:
        status: Current case status string.

    Returns:
        True when the status is DRAFT or REJECTED.
    """
    return CaseStatus(status) in EDITABLE_STATUSES


def _prefetch_ordered_transitions(case: Case) -> Case:
    """Attach transition history ordered by sequence on an in-memory case row.

    Args:
        case: Case instance to prefetch related transitions for.

    Returns:
        The same case instance with ``transitions`` cached in sequence order.
    """
    prefetch_related_objects(
        [case],
        Prefetch(
            "transitions",
            queryset=CaseTransition.objects.order_by("sequence"),
        ),
    )
    return case


def get_case(*, case_id: UUID) -> Case:
    """Load a case with transitions prefetched in sequence order.

    Args:
        case_id: Primary key UUID for the case.

    Returns:
        The matching Case instance with related transitions loaded.

    Raises:
        CaseNotFoundError: When no row exists for the identifier.
    """
    try:
        return Case.objects.prefetch_related(
            Prefetch(
                "transitions",
                queryset=CaseTransition.objects.order_by("sequence"),
            ),
        ).get(pk=case_id)
    except Case.DoesNotExist as missing:
        raise CaseNotFoundError() from missing


def _allocate_case_number() -> str:
    """Fetch the next sequence value and format the external case number.

    Returns:
        A string formatted as CASE-###### using the PostgreSQL sequence.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval('cases_case_number_seq')")
        row = cursor.fetchone()
    if row is None:
        raise CaseServiceError(
            error_code="INTERNAL_SERVER_ERROR",
            detail="An unexpected internal error occurred.",
            http_status=500,
        )
    sequence_value = int(row[0])
    return f"{CASE_NUMBER_PREFIX}-{sequence_value:06d}"


def _assert_expected_version(*, case: Case, expected_version: int | None) -> None:
    """Compare optional expected version against the locked row.

    Args:
        case: Case row already loaded under row lock.
        expected_version: Client-supplied version or None to skip the check.

    Raises:
        VersionConflictError: When expected_version does not match case.version.
    """
    if expected_version is not None and case.version != expected_version:
        raise VersionConflictError()


def create_case(*, case_input: CreateCaseInput) -> Case:
    """Create a new DRAFT case with initial transition history.

    Args:
        case_input: Validated creation fields.

    Returns:
        Persisted Case with transitions prefetched.
    """
    with transaction.atomic():
        case_number = _allocate_case_number()
        case = Case.objects.create(
            case_number=case_number,
            patient_ref=case_input.patient_ref,
            title=case_input.title,
            summary=case_input.summary,
            priority=case_input.priority,
            status=CaseStatus.DRAFT,
            version=1,
            created_by=case_input.created_by,
            assigned_to=case_input.assigned_to,
        )
        CaseTransition.objects.create(
            case=case,
            sequence=1,
            from_status=None,
            to_status=CaseStatus.DRAFT,
            actor=case_input.created_by,
            note="Case created.",
        )
        _prefetch_ordered_transitions(case)
    logger.info(
        "Case created",
        case_id=str(case.id),
        case_number=case.case_number,
        status=case.status,
        version=case.version,
        sequence=1,
    )
    return case


def _has_update_field(update_input: UpdateCaseInput, field_name: str) -> bool:
    """Return whether an update input includes a specific field.

    Args:
        update_input: Partial update payload.
        field_name: Name of the field to inspect.

    Returns:
        True when the field was provided and is not UNSET.
    """
    return getattr(update_input, field_name) is not UNSET


def update_case(*, case_id: UUID, update_input: UpdateCaseInput) -> Case:
    """Apply metadata edits while the case remains in an editable status.

    Args:
        case_id: Primary key UUID for the case.
        update_input: Partial fields to apply.

    Returns:
        Refreshed Case after persistence.

    Raises:
        EmptyUpdateError: When no mutable fields were provided.
        CaseNotFoundError: When the identifier does not exist.
        VersionConflictError: When expected_version does not match.
        CaseNotEditableError: When status disallows edits.
    """
    if not any(
        _has_update_field(update_input, field_name)
        for field_name in ("title", "summary", "priority", "assigned_to")
    ):
        raise EmptyUpdateError()

    with transaction.atomic():
        try:
            case = Case.objects.select_for_update().get(pk=case_id)
        except Case.DoesNotExist as missing:
            raise CaseNotFoundError() from missing

        _assert_expected_version(case=case, expected_version=update_input.expected_version)

        if CaseStatus(case.status) not in EDITABLE_STATUSES:
            raise CaseNotEditableError()

        updated_fields: list[str] = []
        if _has_update_field(update_input, "title"):
            case.title = update_input.title
            updated_fields.append("title")
        if _has_update_field(update_input, "summary"):
            case.summary = update_input.summary
            updated_fields.append("summary")
        if _has_update_field(update_input, "priority"):
            case.priority = update_input.priority
            updated_fields.append("priority")
        if _has_update_field(update_input, "assigned_to"):
            case.assigned_to = update_input.assigned_to
            updated_fields.append("assigned_to")

        case.version += 1
        updated_fields.extend(["version", "updated_at"])
        case.save(update_fields=updated_fields)
        _prefetch_ordered_transitions(case)

    logger.info(
        "Case updated",
        case_id=str(case.id),
        case_number=case.case_number,
        status=case.status,
        version=case.version,
    )
    return case


def transition_case(*, case_id: UUID, transition_input: TransitionCaseInput) -> Case:
    """Advance workflow status and append an immutable transition record.

    Args:
        case_id: Primary key UUID for the case.
        transition_input: Target status, actor, note, and optional version.

    Returns:
        Refreshed Case after the transition.

    Raises:
        CaseNotFoundError: When the identifier does not exist.
        VersionConflictError: When expected_version does not match.
        InvalidTransitionError: When the transition is not allowed.
        RejectionNoteRequiredError: When rejecting without a note.
    """
    target_status = CaseStatus(transition_input.to_status)

    with transaction.atomic():
        try:
            case = Case.objects.select_for_update().get(pk=case_id)
        except Case.DoesNotExist as missing:
            raise CaseNotFoundError() from missing

        _assert_expected_version(case=case, expected_version=transition_input.expected_version)

        current_status = CaseStatus(case.status)
        allowed_targets = ALLOWED_TRANSITIONS[current_status]
        if target_status not in allowed_targets:
            raise InvalidTransitionError()

        note_text = transition_input.note.strip()
        if target_status == CaseStatus.REJECTED and not note_text:
            raise RejectionNoteRequiredError()

        aggregate = CaseTransition.objects.filter(case=case).aggregate(
            max_seq=Max("sequence"),
        )
        max_sequence = aggregate["max_seq"]
        next_sequence = (max_sequence or 0) + 1

        previous_status = case.status
        case.status = target_status.value
        case.version += 1
        case.save(update_fields=["status", "version", "updated_at"])

        CaseTransition.objects.create(
            case=case,
            sequence=next_sequence,
            from_status=previous_status,
            to_status=target_status.value,
            actor=transition_input.actor,
            note=note_text,
        )
        _prefetch_ordered_transitions(case)

    logger.info(
        "Case transitioned",
        case_id=str(case.id),
        case_number=case.case_number,
        from_status=previous_status,
        to_status=case.status,
        version=case.version,
        sequence=next_sequence,
    )
    return case