"""Integration tests for the idempotent ``seed_cases`` management command."""

from __future__ import annotations

import pytest
from django.core.management import call_command

from cases.models import Case, CaseStatus, CaseTransition
from cases.services import TransitionCaseInput, transition_case

_SEED_PATIENT_REFS: tuple[str, ...] = (
    "SYNTH-PAT-001",
    "SYNTH-PAT-002",
    "SYNTH-PAT-003",
    "SYNTH-PAT-004",
    "SYNTH-PAT-005",
    "SYNTH-PAT-006",
)

_EXPECTED_STATUSES: dict[str, str] = {
    "SYNTH-PAT-001": CaseStatus.DRAFT.value,
    "SYNTH-PAT-002": CaseStatus.IN_REVIEW.value,
    "SYNTH-PAT-003": CaseStatus.REJECTED.value,
    "SYNTH-PAT-004": CaseStatus.APPROVED.value,
    "SYNTH-PAT-005": CaseStatus.COMPLETED.value,
    "SYNTH-PAT-006": CaseStatus.COMPLETED.value,
}

_EXPECTED_TRANSITION_COUNTS: dict[str, int] = {
    "SYNTH-PAT-001": 1,
    "SYNTH-PAT-002": 2,
    "SYNTH-PAT-003": 3,
    "SYNTH-PAT-004": 3,
    "SYNTH-PAT-005": 4,
    "SYNTH-PAT-006": 6,
}


def _seed_case_stats() -> tuple[int, dict[str, str], dict[str, int]]:
    """Return counts and per-patient status and transition totals for seed rows."""
    seed_rows = Case.objects.filter(patient_ref__in=_SEED_PATIENT_REFS)
    statuses = {row.patient_ref: row.status for row in seed_rows}
    transition_counts = {
        row.patient_ref: CaseTransition.objects.filter(case_id=row.id).count() for row in seed_rows
    }
    return seed_rows.count(), statuses, transition_counts


@pytest.mark.django_db
def test_seed_cases_creates_six_synthetic_cases_across_all_statuses() -> None:
    """``seed_cases`` creates deterministic synthetic cases for each workflow status."""
    call_command("seed_cases")
    count, statuses, transition_counts = _seed_case_stats()
    assert count == 6
    assert statuses == _EXPECTED_STATUSES
    assert transition_counts == _EXPECTED_TRANSITION_COUNTS


@pytest.mark.django_db
def test_seed_cases_is_idempotent_on_second_run() -> None:
    """Running ``seed_cases`` twice leaves counts and workflow shapes unchanged."""
    call_command("seed_cases")
    first_count, first_statuses, first_transitions = _seed_case_stats()
    call_command("seed_cases")
    second_count, second_statuses, second_transitions = _seed_case_stats()
    assert second_count == first_count == 6
    assert second_statuses == first_statuses
    assert second_transitions == first_transitions


@pytest.mark.django_db
def test_seed_cases_warns_when_draft_seed_advanced_past_target(capsys) -> None:
    """Re-seeding after manually advancing SYNTH-PAT-001 emits a warning, not an error."""
    call_command("seed_cases")
    draft_case = Case.objects.get(patient_ref="SYNTH-PAT-001")
    transition_case(
        case_id=draft_case.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.IN_REVIEW.value,
            actor="manual.user",
            note="Advanced past seed target.",
            expected_version=draft_case.version,
        ),
    )
    call_command("seed_cases")
    captured = capsys.readouterr()
    assert "Skipped SYNTH-PAT-001" in captured.out
    assert "already in IN_REVIEW" in captured.out


@pytest.mark.django_db
def test_seed_cases_seeds_all_six_when_unrelated_user_case_exists(sample_case_factory) -> None:
    """Pre-existing non-seed cases do not block synthetic seed creation."""
    sample_case_factory(patient_ref="SYNTH-PAT-USER-999", title="User created case")
    call_command("seed_cases")
    count, statuses, transition_counts = _seed_case_stats()
    assert count == 6
    assert statuses == _EXPECTED_STATUSES
    assert transition_counts == _EXPECTED_TRANSITION_COUNTS