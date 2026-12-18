"""Shared pytest fixtures for case workflow integration tests."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from uuid import UUID

import pytest
from rest_framework.test import APIClient

from cases.models import Case, CasePriority, CaseStatus
from cases.services import (
    CreateCaseInput,
    TransitionCaseInput,
    create_case,
    transition_case,
)

_REJECT_NOTE = "Documentation incomplete for automated test rejection."


def advance_case_to_status(*, case: Case, target_status: CaseStatus) -> Case:
    """Move a case to ``target_status`` using only allowed workflow transitions.

    Args:
        case: Starting case row (typically ``DRAFT`` after creation).
        target_status: Desired workflow status.

    Returns:
        Case refreshed after the required transitions.

    Raises:
        ValueError: When ``target_status`` cannot be reached from the current row.
    """
    if case.status == target_status.value:
        return case

    path: dict[CaseStatus, tuple[tuple[CaseStatus, str], ...]] = {
        CaseStatus.IN_REVIEW: ((CaseStatus.IN_REVIEW, "Submitted for review."),),
        CaseStatus.REJECTED: (
            (CaseStatus.IN_REVIEW, "Submitted for review."),
            (CaseStatus.REJECTED, _REJECT_NOTE),
        ),
        CaseStatus.APPROVED: (
            (CaseStatus.IN_REVIEW, "Submitted for review."),
            (CaseStatus.APPROVED, "Approved for test."),
        ),
        CaseStatus.COMPLETED: (
            (CaseStatus.IN_REVIEW, "Submitted for review."),
            (CaseStatus.APPROVED, "Approved for test."),
            (CaseStatus.COMPLETED, "Completed for test."),
        ),
    }
    steps = path.get(target_status)
    if steps is None:
        msg = f"Cannot advance case to {target_status.value} from automation helper."
        raise ValueError(msg)

    current = case
    for to_status, note in steps:
        if current.status == to_status.value:
            continue
        current = transition_case(
            case_id=current.id,
            transition_input=TransitionCaseInput(
                to_status=to_status.value,
                actor="test.workflow",
                note=note,
                expected_version=current.version,
            ),
        )
    return current


@pytest.fixture
def api_client() -> APIClient:
    """Return an unauthenticated DRF API client."""
    return APIClient()


@pytest.fixture
def sample_case_factory() -> Callable[..., Case]:
    """Build synthetic cases via ``create_case`` with unique ``SYNTH-PAT-...`` refs."""
    sequence = itertools.count(1)

    def _create_case(
        *,
        patient_ref: str | None = None,
        title: str | None = None,
        created_by: str = "test.actor",
        summary: str = "Synthetic summary for integration tests.",
        priority: str = CasePriority.MEDIUM,
        assigned_to: str = "",
        status: CaseStatus = CaseStatus.DRAFT,
    ) -> Case:
        index = next(sequence)
        ref = patient_ref or f"SYNTH-PAT-TEST-{index:04d}"
        case_title = title or f"Synthetic integration case {index}"
        created = create_case(
            case_input=CreateCaseInput(
                patient_ref=ref,
                title=case_title,
                created_by=created_by,
                summary=summary,
                priority=priority,
                assigned_to=assigned_to,
            ),
        )
        return advance_case_to_status(case=created, target_status=status)

    return _create_case


@pytest.fixture
def thirty_cases(sample_case_factory: Callable[..., Case]) -> list[Case]:
    """Create thirty cases for pagination integration tests."""
    return [sample_case_factory() for _ in range(30)]


@pytest.fixture
def fresh_case_uuid() -> UUID:
    """Return a UUID that is valid but not present in the database."""
    from uuid import uuid4

    return uuid4()