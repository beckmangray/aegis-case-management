"""Integration tests for the case workflow service layer."""

from __future__ import annotations

import threading
from uuid import uuid4

import pytest
from django.db import DatabaseError, connections
from structlog.testing import capture_logs

from cases.exceptions import (
    CaseNotEditableError,
    CaseNotFoundError,
    EmptyUpdateError,
    InvalidTransitionError,
    RejectionNoteRequiredError,
    VersionConflictError,
)
from cases.models import Case, CasePriority, CaseStatus, CaseTransition
from cases.services import (
    CreateCaseInput,
    TransitionCaseInput,
    UpdateCaseInput,
    create_case,
    get_allowed_next_statuses,
    is_case_editable,
    transition_case,
    update_case,
)

_INVALID_TRANSITION_MATRIX: tuple[tuple[CaseStatus, CaseStatus], ...] = (
    (CaseStatus.DRAFT, CaseStatus.DRAFT),
    (CaseStatus.IN_REVIEW, CaseStatus.IN_REVIEW),
    (CaseStatus.REJECTED, CaseStatus.REJECTED),
    (CaseStatus.APPROVED, CaseStatus.APPROVED),
    (CaseStatus.COMPLETED, CaseStatus.COMPLETED),
    (CaseStatus.DRAFT, CaseStatus.APPROVED),
    (CaseStatus.DRAFT, CaseStatus.REJECTED),
    (CaseStatus.DRAFT, CaseStatus.COMPLETED),
    (CaseStatus.IN_REVIEW, CaseStatus.COMPLETED),
    (CaseStatus.IN_REVIEW, CaseStatus.DRAFT),
    (CaseStatus.REJECTED, CaseStatus.APPROVED),
    (CaseStatus.REJECTED, CaseStatus.COMPLETED),
    (CaseStatus.REJECTED, CaseStatus.DRAFT),
    (CaseStatus.APPROVED, CaseStatus.DRAFT),
    (CaseStatus.APPROVED, CaseStatus.IN_REVIEW),
    (CaseStatus.APPROVED, CaseStatus.REJECTED),
    (CaseStatus.COMPLETED, CaseStatus.DRAFT),
    (CaseStatus.COMPLETED, CaseStatus.IN_REVIEW),
    (CaseStatus.COMPLETED, CaseStatus.APPROVED),
    (CaseStatus.COMPLETED, CaseStatus.REJECTED),
)

_PHI_SENTINEL_TITLE = "PHI_SENTINEL_TITLE_7c11"
_PHI_SENTINEL_SUMMARY = "PHI_SENTINEL_SUMMARY_7c11"
_PHI_SENTINEL_NOTE = "PHI_SENTINEL_NOTE_7c11"
_PHI_SENTINEL_PATIENT = "SYNTH-PHI-SENTINEL-PAT-7c11"
_PHI_SENTINEL_ACTOR = "PHI_SENTINEL_ACTOR_7c11"
_PHI_SENTINEL_CREATED_BY = "PHI_SENTINEL_CREATED_BY_7c11"


def _transition_payload(
    *,
    case: Case,
    to_status: CaseStatus,
    note: str = "",
) -> TransitionCaseInput:
    """Build a transition input aligned with the locked case version."""
    return TransitionCaseInput(
        to_status=to_status.value,
        actor="test.workflow",
        note=note,
        expected_version=case.version,
    )


@pytest.mark.django_db
def test_create_case_returns_prefetched_transitions_without_post_commit_get_case(
    mocker,
) -> None:
    """``create_case`` prefetches transitions inside the transaction boundary."""
    get_case_spy = mocker.patch("cases.services.get_case")
    created = create_case(
        case_input=CreateCaseInput(
            patient_ref="SYNTH-PAT-SVC",
            title="Service prefetch test",
            created_by="test.actor",
            summary="",
            priority=CasePriority.MEDIUM,
            assigned_to="",
        ),
    )
    get_case_spy.assert_not_called()
    assert "transitions" in created._prefetched_objects_cache
    sequences = list(created.transitions.values_list("sequence", flat=True))
    assert sequences == [1]


@pytest.mark.django_db
def test_update_case_uses_update_fields_and_prefetches_without_get_case(
    mocker,
    sample_case_factory,
) -> None:
    """``update_case`` saves only mutated columns and avoids post-commit reload."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    get_case_spy = mocker.patch("cases.services.get_case")
    save_spy = mocker.spy(Case, "save")
    updated = update_case(
        case_id=case.id,
        update_input=UpdateCaseInput(title="New title", expected_version=case.version),
    )
    get_case_spy.assert_not_called()
    save_spy.assert_called_once()
    assert save_spy.call_args.kwargs.get("update_fields") == [
        "title",
        "version",
        "updated_at",
    ]
    assert list(updated.transitions.values_list("sequence", flat=True)) == [1]


@pytest.mark.django_db
def test_transition_case_uses_update_fields_and_prefetches_without_get_case(
    mocker,
    sample_case_factory,
) -> None:
    """``transition_case`` saves status/version only and returns prefetched history."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    get_case_spy = mocker.patch("cases.services.get_case")
    save_spy = mocker.spy(Case, "save")
    transitioned = transition_case(
        case_id=case.id,
        transition_input=_transition_payload(case=case, to_status=CaseStatus.IN_REVIEW),
    )
    get_case_spy.assert_not_called()
    save_spy.assert_called_once()
    assert save_spy.call_args.kwargs.get("update_fields") == [
        "status",
        "version",
        "updated_at",
    ]
    assert list(transitioned.transitions.values_list("sequence", flat=True)) == [1, 2]


@pytest.mark.django_db
def test_transition_case_completes_happy_path_draft_to_completed(sample_case_factory) -> None:
    """Workflow advances through review, approval, and completion with consistent history."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    assert case.status == CaseStatus.DRAFT.value
    assert case.version == 1
    assert get_allowed_next_statuses(case.status) == ["IN_REVIEW"]
    assert is_case_editable(case.status) is True
    assert list(case.transitions.values_list("sequence", flat=True)) == [1]

    in_review = transition_case(
        case_id=case.id,
        transition_input=_transition_payload(
            case=case,
            to_status=CaseStatus.IN_REVIEW,
            note="Submit",
        ),
    )
    assert in_review.status == CaseStatus.IN_REVIEW.value
    assert in_review.version == 2
    assert is_case_editable(in_review.status) is False
    review_history = in_review.transitions.order_by("sequence")
    assert review_history.count() == 2
    second = review_history.get(sequence=2)
    assert second.from_status == CaseStatus.DRAFT.value
    assert second.to_status == CaseStatus.IN_REVIEW.value

    approved = transition_case(
        case_id=in_review.id,
        transition_input=_transition_payload(
            case=in_review,
            to_status=CaseStatus.APPROVED,
            note="Approve",
        ),
    )
    assert approved.status == CaseStatus.APPROVED.value
    assert approved.version == 3
    assert get_allowed_next_statuses(approved.status) == ["COMPLETED"]

    completed = transition_case(
        case_id=approved.id,
        transition_input=_transition_payload(
            case=approved,
            to_status=CaseStatus.COMPLETED,
            note="Complete",
        ),
    )
    assert completed.status == CaseStatus.COMPLETED.value
    assert completed.version == 4
    assert get_allowed_next_statuses(completed.status) == []
    assert list(completed.transitions.values_list("sequence", flat=True)) == [1, 2, 3, 4]


@pytest.mark.parametrize("rejection_note", ["", "   "])
@pytest.mark.django_db
def test_transition_case_rejects_rejection_without_note_and_leaves_db_unchanged(
    sample_case_factory,
    rejection_note: str,
) -> None:
    """Rejecting without substantive note does not mutate case rows or history."""
    case = sample_case_factory(status=CaseStatus.IN_REVIEW)
    case_id = case.id
    before = Case.objects.get(pk=case_id)
    before_version = before.version
    before_status = before.status
    before_count = CaseTransition.objects.filter(case_id=case_id).count()

    with pytest.raises(RejectionNoteRequiredError):
        transition_case(
            case_id=case_id,
            transition_input=TransitionCaseInput(
                to_status=CaseStatus.REJECTED.value,
                actor="reviewer",
                note=rejection_note,
                expected_version=before.version,
            ),
        )

    after = Case.objects.get(pk=case_id)
    assert after.status == before_status
    assert after.version == before_version
    assert CaseTransition.objects.filter(case_id=case_id).count() == before_count


@pytest.mark.django_db
def test_transition_case_supports_rejection_resubmit_and_completion(
    sample_case_factory,
) -> None:
    """Rejected cases can be edited, resubmitted, approved, and completed."""
    case = sample_case_factory(status=CaseStatus.IN_REVIEW)
    rejected = transition_case(
        case_id=case.id,
        transition_input=_transition_payload(
            case=case,
            to_status=CaseStatus.REJECTED,
            note="Missing documentation.",
        ),
    )
    assert rejected.status == CaseStatus.REJECTED.value
    assert is_case_editable(rejected.status) is True

    edited = update_case(
        case_id=rejected.id,
        update_input=UpdateCaseInput(title="Corrected title", expected_version=rejected.version),
    )
    assert edited.version == rejected.version + 1

    resubmitted = transition_case(
        case_id=edited.id,
        transition_input=_transition_payload(
            case=edited,
            to_status=CaseStatus.IN_REVIEW,
            note="Resubmit",
        ),
    )
    approved = transition_case(
        case_id=resubmitted.id,
        transition_input=_transition_payload(
            case=resubmitted,
            to_status=CaseStatus.APPROVED,
            note="Approve",
        ),
    )
    completed = transition_case(
        case_id=approved.id,
        transition_input=_transition_payload(
            case=approved,
            to_status=CaseStatus.COMPLETED,
            note="Done",
        ),
    )
    assert completed.status == CaseStatus.COMPLETED.value


@pytest.mark.parametrize(
    ("current_status", "target_status"),
    _INVALID_TRANSITION_MATRIX,
)
@pytest.mark.django_db
def test_transition_case_rejects_disallowed_transition_without_db_mutation(
    sample_case_factory,
    current_status: CaseStatus,
    target_status: CaseStatus,
) -> None:
    """Disallowed workflow edges leave status, version, and history untouched."""
    case = sample_case_factory(status=current_status)
    case_id = case.id
    before = Case.objects.get(pk=case_id)
    before_status = before.status
    before_version = before.version
    before_count = CaseTransition.objects.filter(case_id=case_id).count()
    note = "Documentation gap." if target_status == CaseStatus.REJECTED else ""

    with pytest.raises(InvalidTransitionError):
        transition_case(
            case_id=case_id,
            transition_input=TransitionCaseInput(
                to_status=target_status.value,
                actor="test.workflow",
                note=note,
                expected_version=before.version,
            ),
        )

    after = Case.objects.get(pk=case_id)
    assert after.status == before_status
    assert after.version == before_version
    assert CaseTransition.objects.filter(case_id=case_id).count() == before_count


@pytest.mark.django_db
def test_update_case_succeeds_in_draft_and_preserves_omitted_fields(sample_case_factory) -> None:
    """Draft metadata updates touch only provided fields and bump ``version``."""
    case = sample_case_factory(
        status=CaseStatus.DRAFT,
        title="Original title",
        summary="Original summary",
        assigned_to="assignee.one",
    )
    updated = update_case(
        case_id=case.id,
        update_input=UpdateCaseInput(title="Updated title", expected_version=case.version),
    )
    refreshed = Case.objects.get(pk=case.id)
    assert refreshed.title == "Updated title"
    assert refreshed.summary == "Original summary"
    assert refreshed.assigned_to == "assignee.one"
    assert refreshed.version == case.version + 1
    assert updated.version == refreshed.version


@pytest.mark.django_db
def test_update_case_allows_clearing_assigned_to_in_rejected(sample_case_factory) -> None:
    """Rejected cases may clear ``assigned_to`` explicitly."""
    case = sample_case_factory(status=CaseStatus.REJECTED, assigned_to="assignee.two")
    updated = update_case(
        case_id=case.id,
        update_input=UpdateCaseInput(assigned_to="", expected_version=case.version),
    )
    assert updated.assigned_to == ""


@pytest.mark.django_db
def test_update_case_raises_empty_update_error_when_all_fields_unset() -> None:
    """PATCH-equivalent service calls without mutable fields raise ``EmptyUpdateError``."""
    with pytest.raises(EmptyUpdateError):
        update_case(case_id=uuid4(), update_input=UpdateCaseInput())


@pytest.mark.parametrize(
    "locked_status",
    [CaseStatus.IN_REVIEW, CaseStatus.APPROVED, CaseStatus.COMPLETED],
)
@pytest.mark.django_db
def test_update_case_raises_not_editable_error_in_locked_statuses(
    sample_case_factory,
    locked_status: CaseStatus,
) -> None:
    """Metadata edits are blocked once review or terminal states are reached."""
    case = sample_case_factory(status=locked_status)
    with pytest.raises(CaseNotEditableError):
        update_case(
            case_id=case.id,
            update_input=UpdateCaseInput(title="Blocked edit", expected_version=case.version),
        )


@pytest.mark.django_db
def test_update_case_raises_not_found_for_missing_uuid() -> None:
    """Missing identifiers surface ``CaseNotFoundError`` during updates."""
    with pytest.raises(CaseNotFoundError):
        update_case(
            case_id=uuid4(),
            update_input=UpdateCaseInput(title="Missing case"),
        )


@pytest.mark.django_db
def test_update_case_raises_version_conflict_on_mismatched_expected_version(
    sample_case_factory,
) -> None:
    """Stale ``expected_version`` values abort metadata updates."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    with pytest.raises(VersionConflictError):
        update_case(
            case_id=case.id,
            update_input=UpdateCaseInput(
                title="Stale write",
                expected_version=case.version + 99,
            ),
        )


@pytest.mark.django_db
def test_update_case_succeeds_when_expected_version_matches_or_is_omitted(
    sample_case_factory,
) -> None:
    """Updates proceed when concurrency checks pass or are omitted."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    matched = update_case(
        case_id=case.id,
        update_input=UpdateCaseInput(title="Matched version", expected_version=case.version),
    )
    omitted = update_case(
        case_id=matched.id,
        update_input=UpdateCaseInput(summary="No version supplied"),
    )
    assert omitted.summary == "No version supplied"


@pytest.mark.django_db
def test_transition_case_raises_not_found_for_missing_uuid() -> None:
    """Missing identifiers surface ``CaseNotFoundError`` during transitions."""
    with pytest.raises(CaseNotFoundError):
        transition_case(
            case_id=uuid4(),
            transition_input=TransitionCaseInput(
                to_status=CaseStatus.IN_REVIEW.value,
                actor="actor",
                note="note",
            ),
        )


@pytest.mark.django_db
def test_transition_case_raises_version_conflict_without_db_mutation(sample_case_factory) -> None:
    """Stale transition attempts do not mutate workflow state."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    case_id = case.id
    before = Case.objects.get(pk=case_id)
    before_count = CaseTransition.objects.filter(case_id=case_id).count()

    with pytest.raises(VersionConflictError):
        transition_case(
            case_id=case_id,
            transition_input=TransitionCaseInput(
                to_status=CaseStatus.IN_REVIEW.value,
                actor="actor",
                note="Submit",
                expected_version=before.version + 10,
            ),
        )

    after = Case.objects.get(pk=case_id)
    assert after.status == before.status
    assert after.version == before.version
    assert CaseTransition.objects.filter(case_id=case_id).count() == before_count


@pytest.mark.django_db
def test_transition_case_succeeds_when_expected_version_matches_or_is_omitted(
    sample_case_factory,
) -> None:
    """Transitions honor optimistic concurrency when provided."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    matched = transition_case(
        case_id=case.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.IN_REVIEW.value,
            actor="actor",
            note="Submit",
            expected_version=case.version,
        ),
    )
    omitted = transition_case(
        case_id=matched.id,
        transition_input=TransitionCaseInput(
            to_status=CaseStatus.APPROVED.value,
            actor="actor",
            note="Approve",
        ),
    )
    assert omitted.status == CaseStatus.APPROVED.value


@pytest.mark.django_db
def test_create_case_rolls_back_when_transition_insert_raises_database_error(mocker) -> None:
    """Failed initial history inserts roll back the case row."""
    mocker.patch(
        "cases.services.CaseTransition.objects.create",
        side_effect=DatabaseError("simulated insert failure"),
    )
    before_count = Case.objects.count()
    with pytest.raises(DatabaseError):
        create_case(
            case_input=CreateCaseInput(
                patient_ref=_PHI_SENTINEL_PATIENT,
                title=_PHI_SENTINEL_TITLE,
                created_by=_PHI_SENTINEL_CREATED_BY,
                summary=_PHI_SENTINEL_SUMMARY,
                priority=CasePriority.MEDIUM,
                assigned_to="",
            ),
        )
    assert Case.objects.count() == before_count


@pytest.mark.django_db
def test_transition_case_rolls_back_when_transition_insert_raises_database_error(
    mocker,
    sample_case_factory,
) -> None:
    """Failed transition inserts roll back status and version changes."""
    case = sample_case_factory(status=CaseStatus.DRAFT)
    case_id = case.id
    before = Case.objects.get(pk=case_id)
    mocker.patch(
        "cases.services.CaseTransition.objects.create",
        side_effect=DatabaseError("simulated insert failure"),
    )
    with pytest.raises(DatabaseError):
        transition_case(
            case_id=case_id,
            transition_input=_transition_payload(case=before, to_status=CaseStatus.IN_REVIEW),
        )
    after = Case.objects.get(pk=case_id)
    assert after.status == before.status
    assert after.version == before.version
    assert CaseTransition.objects.filter(case_id=case_id).count() == 1


@pytest.mark.django_db(transaction=True)
def test_transition_case_row_lock_contention_allows_one_winner(sample_case_factory) -> None:
    """Concurrent opposing transitions serialize so exactly one path succeeds."""
    case = sample_case_factory(status=CaseStatus.IN_REVIEW)
    case_id = case.id
    results: list[str] = []
    barrier = threading.Barrier(2)

    def approve_worker() -> None:
        connections.close_all()
        try:
            barrier.wait(timeout=5)
            transition_case(
                case_id=case_id,
                transition_input=TransitionCaseInput(
                    to_status=CaseStatus.APPROVED.value,
                    actor="approver",
                    note="Approve concurrent",
                    expected_version=None,
                ),
            )
            results.append("approved")
        except InvalidTransitionError:
            results.append("approve_blocked")
        finally:
            connections.close_all()

    def reject_worker() -> None:
        connections.close_all()
        try:
            barrier.wait(timeout=5)
            transition_case(
                case_id=case_id,
                transition_input=TransitionCaseInput(
                    to_status=CaseStatus.REJECTED.value,
                    actor="reviewer",
                    note="Reject concurrent",
                    expected_version=None,
                ),
            )
            results.append("rejected")
        except InvalidTransitionError:
            results.append("reject_blocked")
        finally:
            connections.close_all()

    first = threading.Thread(target=approve_worker)
    second = threading.Thread(target=reject_worker)
    first.start()
    second.start()
    first.join()
    second.join()

    assert sorted(results) in (["approve_blocked", "rejected"], ["approved", "reject_blocked"])
    final_case = Case.objects.get(pk=case_id)
    sequences = list(
        CaseTransition.objects.filter(case_id=case_id).order_by("sequence").values_list(
            "sequence",
            flat=True,
        ),
    )
    assert sequences == [1, 2, 3]
    assert final_case.version == 3
    assert final_case.status in {CaseStatus.APPROVED.value, CaseStatus.REJECTED.value}


@pytest.mark.django_db
def test_service_logs_redact_phi_sentinels_during_mutations() -> None:
    """Success logs never include sentinel PHI strings from mutation inputs."""
    with capture_logs() as captured:
        created = create_case(
            case_input=CreateCaseInput(
                patient_ref=_PHI_SENTINEL_PATIENT,
                title=_PHI_SENTINEL_TITLE,
                created_by=_PHI_SENTINEL_CREATED_BY,
                summary=_PHI_SENTINEL_SUMMARY,
                priority=CasePriority.MEDIUM,
                assigned_to=_PHI_SENTINEL_ACTOR,
            ),
        )
        update_case(
            case_id=created.id,
            update_input=UpdateCaseInput(
                title=_PHI_SENTINEL_TITLE,
                expected_version=created.version,
            ),
        )
        transition_case(
            case_id=created.id,
            transition_input=TransitionCaseInput(
                to_status=CaseStatus.IN_REVIEW.value,
                actor=_PHI_SENTINEL_ACTOR,
                note=_PHI_SENTINEL_NOTE,
                expected_version=created.version + 1,
            ),
        )
    serialized = " ".join(str(entry) for entry in captured)
    assert _PHI_SENTINEL_TITLE not in serialized
    assert _PHI_SENTINEL_SUMMARY not in serialized
    assert _PHI_SENTINEL_NOTE not in serialized
    assert _PHI_SENTINEL_PATIENT not in serialized
    assert _PHI_SENTINEL_ACTOR not in serialized
    assert _PHI_SENTINEL_CREATED_BY not in serialized