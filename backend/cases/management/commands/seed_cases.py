"""Idempotent synthetic case seeding for local demos and assessments."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from django.core.management.base import BaseCommand

from cases.models import Case, CasePriority, CaseStatus
from cases.services import (
    CreateCaseInput,
    TransitionCaseInput,
    UpdateCaseInput,
    create_case,
    get_case,
    transition_case,
    update_case,
)

SEED_ACTOR: Final[str] = "aegis-seed"
REJECTION_NOTE: Final[str] = "Missing required clinical documentation for approval."


@dataclass(frozen=True, slots=True)
class SeedCaseDefinition:
    """Definition of one deterministic synthetic seed case."""

    patient_ref: str
    title: str
    summary: str
    priority: str
    assigned_to: str
    target_status: CaseStatus
    workflow: tuple[Callable[[Case], Case], ...]


def _submit_for_review(case: Case) -> Case:
    """Move a DRAFT case into review when still editable as draft.

    Args:
        case: Current case row.

    Returns:
        Updated case after transition or the unchanged row when already past DRAFT.
    """
    if case.status != CaseStatus.DRAFT.value:
        return get_case(case_id=case.id)
    return transition_case(
        case_id=case.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.IN_REVIEW.value,
            actor=SEED_ACTOR,
            note="Submitted for clinical review.",
            expected_version=case.version,
        ),
    )


def _reject_for_documentation(case: Case) -> Case:
    """Reject an in-review case when documentation is incomplete.

    Args:
        case: Current case row.

    Returns:
        Updated case after rejection or unchanged when not in review.
    """
    if case.status != CaseStatus.IN_REVIEW.value:
        return get_case(case_id=case.id)
    if case.transitions.filter(to_status=CaseStatus.REJECTED).exists():
        return get_case(case_id=case.id)
    return transition_case(
        case_id=case.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.REJECTED.value,
            actor=SEED_ACTOR,
            note=REJECTION_NOTE,
            expected_version=case.version,
        ),
    )


def _apply_post_rejection_edit(case: Case) -> Case:
    """Apply a metadata correction while a case is rejected.

    Args:
        case: Current case row.

    Returns:
        Updated case after patch or unchanged when not rejected.
    """
    if case.status != CaseStatus.REJECTED.value:
        return get_case(case_id=case.id)
    return update_case(
        case_id=case.id,
        update_input=UpdateCaseInput(
            summary="Updated documentation attached per reviewer feedback.",
            expected_version=case.version,
        ),
    )


def _resubmit_after_rejection(case: Case) -> Case:
    """Resubmit a rejected case into review.

    Args:
        case: Current case row.

    Returns:
        Updated case after resubmission or unchanged when not rejected.
    """
    if case.status != CaseStatus.REJECTED.value:
        return get_case(case_id=case.id)
    return transition_case(
        case_id=case.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.IN_REVIEW.value,
            actor=SEED_ACTOR,
            note="Resubmitted after documentation updates.",
            expected_version=case.version,
        ),
    )


def _approve_case(case: Case) -> Case:
    """Approve a case that is currently in review.

    Args:
        case: Current case row.

    Returns:
        Updated case after approval or unchanged when not in review.
    """
    if case.status != CaseStatus.IN_REVIEW.value:
        return get_case(case_id=case.id)
    return transition_case(
        case_id=case.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.APPROVED.value,
            actor=SEED_ACTOR,
            note="Approved for care coordination.",
            expected_version=case.version,
        ),
    )


def _complete_case(case: Case) -> Case:
    """Mark an approved case as completed.

    Args:
        case: Current case row.

    Returns:
        Updated case after completion or unchanged when not approved.
    """
    if case.status != CaseStatus.APPROVED.value:
        return get_case(case_id=case.id)
    return transition_case(
        case_id=case.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.COMPLETED.value,
            actor=SEED_ACTOR,
            note="Workflow completed successfully.",
            expected_version=case.version,
        ),
    )


SEED_DEFINITIONS: tuple[SeedCaseDefinition, ...] = (
    SeedCaseDefinition(
        patient_ref="SYNTH-PAT-001",
        title="Synthetic annual wellness review",
        summary="Routine preventive visit scheduling and screening checklist.",
        priority=CasePriority.LOW,
        assigned_to="clinician.demo",
        target_status=CaseStatus.DRAFT,
        workflow=(),
    ),
    SeedCaseDefinition(
        patient_ref="SYNTH-PAT-002",
        title="Synthetic cardiology referral",
        summary="Referral for abnormal ECG findings requiring specialist review.",
        priority=CasePriority.HIGH,
        assigned_to="coordinator.demo",
        target_status=CaseStatus.IN_REVIEW,
        workflow=(_submit_for_review,),
    ),
    SeedCaseDefinition(
        patient_ref="SYNTH-PAT-003",
        title="Synthetic medication reconciliation",
        summary="Post-discharge medication list verification.",
        priority=CasePriority.MEDIUM,
        assigned_to="pharmacist.demo",
        target_status=CaseStatus.REJECTED,
        workflow=(_submit_for_review, _reject_for_documentation),
    ),
    SeedCaseDefinition(
        patient_ref="SYNTH-PAT-004",
        title="Synthetic imaging follow-up",
        summary="Follow-up imaging order after incidental finding.",
        priority=CasePriority.MEDIUM,
        assigned_to="radiology.demo",
        target_status=CaseStatus.APPROVED,
        workflow=(_submit_for_review, _approve_case),
    ),
    SeedCaseDefinition(
        patient_ref="SYNTH-PAT-005",
        title="Synthetic discharge planning",
        summary="Coordinated discharge plan with home health services.",
        priority=CasePriority.HIGH,
        assigned_to="socialwork.demo",
        target_status=CaseStatus.COMPLETED,
        workflow=(_submit_for_review, _approve_case, _complete_case),
    ),
    SeedCaseDefinition(
        patient_ref="SYNTH-PAT-006",
        title="Synthetic multi-step quality review",
        summary="Quality review case demonstrating rejection and resubmission.",
        priority=CasePriority.MEDIUM,
        assigned_to="quality.demo",
        target_status=CaseStatus.COMPLETED,
        workflow=(
            _submit_for_review,
            _reject_for_documentation,
            _apply_post_rejection_edit,
            _resubmit_after_rejection,
            _approve_case,
            _complete_case,
        ),
    ),
)


def _get_or_create_seed_case(seed: SeedCaseDefinition) -> Case:
    """Load an existing seed case or create it through the service layer.

    Args:
        seed: Seed definition keyed by patient_ref and title.

    Returns:
        Case row matching the seed identity.
    """
    existing = Case.objects.filter(patient_ref=seed.patient_ref, title=seed.title).first()
    if existing is not None:
        return get_case(case_id=existing.id)
    created = create_case(
        case_input=CreateCaseInput(
            patient_ref=seed.patient_ref,
            title=seed.title,
            created_by=SEED_ACTOR,
            summary=seed.summary,
            priority=seed.priority,
            assigned_to=seed.assigned_to,
        ),
    )
    return created


def _run_seed_workflow(case: Case, seed: SeedCaseDefinition) -> Case:
    """Apply remaining workflow steps until the seed reaches its target status.

    Args:
        case: Case row to advance.
        seed: Seed definition including workflow callbacks.

    Returns:
        Case at the target status after idempotent step execution.
    """
    current = case
    if current.status == seed.target_status.value:
        return current
    for step in seed.workflow:
        current = step(current)
    return current


class Command(BaseCommand):
    """Seed deterministic synthetic cases for local demonstrations."""

    help = "Create or resume synthetic clinical cases idempotently."

    def handle(self, *args: object, **options: object) -> None:
        """Execute seed definitions without disturbing unrelated cases.

        Args:
            *args: Unused positional arguments from Django.
            **options: Unused keyword options from Django.
        """
        for seed in SEED_DEFINITIONS:
            case = _get_or_create_seed_case(seed)
            result = _run_seed_workflow(case, seed)
            if result.status != seed.target_status.value:
                self.stdout.write(
                    self.style.WARNING(
                        f"Skipped {seed.patient_ref} ({seed.title}): already in {result.status}",
                    ),
                )
                continue
            self.stdout.write(
                self.style.SUCCESS(
                    f"Seeded {seed.patient_ref} ({seed.title}) -> {seed.target_status.value}",
                ),
            )