"""Database integration tests for case models and immutability constraints."""

from __future__ import annotations

import re

import pytest
from django.db import IntegrityError
from django.db.models import ProtectedError

from cases.exceptions import TransitionHistoryImmutableError
from cases.models import MAX_NOTE_LENGTH, MAX_SUMMARY_LENGTH, Case, CaseStatus, CaseTransition

CASE_NUMBER_PATTERN = re.compile(r"^CASE-[0-9]{6,}$")


@pytest.mark.django_db
def test_check_constraint_rejects_invalid_case_status(sample_case_factory) -> None:
    """Database rejects status values outside ``CaseStatus`` choices."""
    case = sample_case_factory()
    with pytest.raises(IntegrityError):
        Case.objects.filter(pk=case.pk).update(status="INVALID")


@pytest.mark.django_db
def test_check_constraint_rejects_invalid_case_priority(sample_case_factory) -> None:
    """Database rejects priority values outside ``CasePriority`` choices."""
    case = sample_case_factory()
    with pytest.raises(IntegrityError):
        Case.objects.filter(pk=case.pk).update(priority="INVALID")


@pytest.mark.django_db
def test_check_constraint_rejects_overlong_case_summary(sample_case_factory) -> None:
    """Summary text longer than ``MAX_SUMMARY_LENGTH`` violates a check constraint."""
    case = sample_case_factory()
    with pytest.raises(IntegrityError):
        Case.objects.filter(pk=case.pk).update(summary="s" * (MAX_SUMMARY_LENGTH + 1))


@pytest.mark.django_db
def test_check_constraint_rejects_overlong_transition_note(sample_case_factory) -> None:
    """Transition notes longer than ``MAX_NOTE_LENGTH`` violate a check constraint."""
    case = sample_case_factory(status=CaseStatus.IN_REVIEW)
    with pytest.raises(IntegrityError):
        CaseTransition.objects.create(
            case=case,
            sequence=99,
            from_status=CaseStatus.IN_REVIEW,
            to_status=CaseStatus.APPROVED,
            actor="test.actor",
            note="n" * (MAX_NOTE_LENGTH + 1),
        )


@pytest.mark.django_db
def test_case_number_matches_sequence_pattern_and_is_unique_across_created_cases(
    sample_case_factory,
) -> None:
    """``case_number`` values follow ``CASE-######`` formatting and stay unique."""
    first = sample_case_factory()
    second = sample_case_factory()
    third = sample_case_factory()
    numbers = {first.case_number, second.case_number, third.case_number}
    assert len(numbers) == 3
    assert CASE_NUMBER_PATTERN.match(first.case_number) is not None
    assert CASE_NUMBER_PATTERN.match(second.case_number) is not None
    assert CASE_NUMBER_PATTERN.match(third.case_number) is not None


@pytest.mark.django_db
def test_case_transition_sequence_orders_as_one_two_three(sample_case_factory) -> None:
    """Per-case transition history uses monotonic ``1, 2, 3`` sequencing."""
    case = sample_case_factory(status=CaseStatus.IN_REVIEW)
    sequences = list(case.transitions.order_by("sequence").values_list("sequence", flat=True))
    assert sequences == [1, 2]


@pytest.mark.django_db
def test_unique_constraint_raises_integrity_error_on_duplicate_sequence(
    sample_case_factory,
) -> None:
    """Duplicate ``(case, sequence)`` pairs are rejected by the database."""
    case = sample_case_factory()
    with pytest.raises(IntegrityError):
        CaseTransition.objects.create(
            case=case,
            sequence=1,
            from_status=None,
            to_status=CaseStatus.DRAFT,
            actor="test.actor",
            note="duplicate sequence attempt",
        )


@pytest.mark.parametrize("invalid_note", ["", "   \t\n  "])
@pytest.mark.django_db
def test_check_constraint_rejects_rejected_transition_without_note(
    sample_case_factory,
    invalid_note: str,
) -> None:
    """Rejecting without substantive note text violates the database check constraint."""
    case = sample_case_factory(status=CaseStatus.IN_REVIEW)
    with pytest.raises(IntegrityError):
        CaseTransition.objects.create(
            case=case,
            sequence=99,
            from_status=CaseStatus.IN_REVIEW,
            to_status=CaseStatus.REJECTED,
            actor="test.actor",
            note=invalid_note,
        )


@pytest.mark.django_db
def test_case_transition_instance_save_update_raises_immutable_error(sample_case_factory) -> None:
    """Updating an existing transition row via ``save()`` is forbidden."""
    case = sample_case_factory()
    transition = case.transitions.get(sequence=1)
    transition.note = "mutated note"
    with pytest.raises(TransitionHistoryImmutableError):
        transition.save()


@pytest.mark.django_db
def test_case_transition_instance_delete_raises_immutable_error(sample_case_factory) -> None:
    """Deleting transition rows is forbidden at the instance layer."""
    case = sample_case_factory()
    transition = case.transitions.get(sequence=1)
    with pytest.raises(TransitionHistoryImmutableError):
        transition.delete()


@pytest.mark.django_db
def test_case_transition_queryset_update_raises_immutable_error(sample_case_factory) -> None:
    """Bulk ``update()`` on transition querysets is forbidden."""
    case = sample_case_factory()
    with pytest.raises(TransitionHistoryImmutableError):
        CaseTransition.objects.filter(case=case).update(note="blocked")


@pytest.mark.django_db
def test_case_transition_queryset_delete_raises_immutable_error(sample_case_factory) -> None:
    """Bulk ``delete()`` on transition querysets is forbidden."""
    case = sample_case_factory()
    with pytest.raises(TransitionHistoryImmutableError):
        CaseTransition.objects.filter(case=case).delete()


@pytest.mark.django_db
def test_case_transition_bulk_update_raises_immutable_error(sample_case_factory) -> None:
    """``bulk_update()`` cannot mutate historical rows."""
    case = sample_case_factory()
    transition = case.transitions.get(sequence=1)
    with pytest.raises(TransitionHistoryImmutableError):
        CaseTransition.objects.bulk_update([transition], ["note"])


@pytest.mark.django_db
def test_case_transition_bulk_create_with_update_conflicts_raises_immutable_error() -> None:
    """Upsert-style ``bulk_create`` is blocked before hitting the database."""
    with pytest.raises(TransitionHistoryImmutableError):
        CaseTransition.objects.bulk_create([], update_conflicts=True)


@pytest.mark.django_db
def test_case_transition_base_manager_update_raises_immutable_error(sample_case_factory) -> None:
    """The default manager blocks ``_base_manager.update()`` bypass attempts."""
    case = sample_case_factory()
    with pytest.raises(TransitionHistoryImmutableError):
        CaseTransition._base_manager.filter(case=case).update(note="blocked")


@pytest.mark.django_db
def test_protect_foreign_key_blocks_case_delete_when_transitions_exist(
    sample_case_factory,
) -> None:
    """Cases with history cannot be deleted while transitions reference them."""
    case = sample_case_factory()
    with pytest.raises(ProtectedError):
        case.delete()


@pytest.mark.django_db
def test_case_str_returns_case_number(sample_case_factory) -> None:
    """``Case.__str__`` renders the external case number."""
    case = sample_case_factory()
    assert str(case) == case.case_number


@pytest.mark.django_db
def test_case_transition_str_returns_case_number_and_sequence(sample_case_factory) -> None:
    """``CaseTransition.__str__`` renders ``CASE-######`` with sequence suffix."""
    case = sample_case_factory()
    transition = case.transitions.get(sequence=1)
    assert str(transition) == f"{case.case_number}#1"