"""Persistent models for clinical cases and immutable transition history."""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Value
from django.db.models.functions import Length
from django.db.models.lookups import LessThanOrEqual

from cases.exceptions import TransitionHistoryImmutableError

CASE_NUMBER_PREFIX = "CASE"
CASE_NUMBER_SEQUENCE = "cases_case_number_seq"
MAX_SUMMARY_LENGTH = 4000
MAX_NOTE_LENGTH = 2000


class CaseStatus(models.TextChoices):
    """Workflow states for a clinical case."""

    DRAFT = "DRAFT", "Draft"
    IN_REVIEW = "IN_REVIEW", "In review"
    REJECTED = "REJECTED", "Rejected"
    APPROVED = "APPROVED", "Approved"
    COMPLETED = "COMPLETED", "Completed"


class CasePriority(models.TextChoices):
    """Priority levels for triage and scheduling."""

    LOW = "LOW", "Low"
    MEDIUM = "MEDIUM", "Medium"
    HIGH = "HIGH", "High"


class Case(models.Model):
    """A clinical case record with workflow status and editable metadata."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_number = models.CharField(max_length=32, unique=True, editable=False)
    patient_ref = models.CharField(max_length=64)
    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True, default="")
    priority = models.CharField(
        max_length=16,
        choices=CasePriority.choices,
        default=CasePriority.MEDIUM,
    )
    status = models.CharField(
        max_length=16,
        choices=CaseStatus.choices,
        default=CaseStatus.DRAFT,
    )
    version = models.PositiveIntegerField(default=1)
    created_by = models.CharField(max_length=120)
    assigned_to = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Database ordering, indexes, and integrity constraints for cases."""

        ordering = ["-created_at", "-case_number"]
        indexes = [
            models.Index(fields=["status", "-created_at"]),
            models.Index(fields=["priority", "-created_at"]),
            models.Index(fields=["-created_at", "-case_number"], name="cases_case_created_num_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                name="cases_case_version_gte_1",
                condition=models.Q(version__gte=1),
            ),
            models.CheckConstraint(
                name="cases_case_status_valid",
                condition=models.Q(status__in=CaseStatus.values),
            ),
            models.CheckConstraint(
                name="cases_case_priority_valid",
                condition=models.Q(priority__in=CasePriority.values),
            ),
            models.CheckConstraint(
                name="cases_case_summary_max_len",
                condition=LessThanOrEqual(Length("summary"), Value(MAX_SUMMARY_LENGTH)),
            ),
        ]

    def __str__(self) -> str:
        """Return the human-facing case number for admin listings."""
        return self.case_number


class CaseTransitionQuerySet(models.QuerySet):
    """QuerySet that blocks bulk mutation of immutable transition rows."""

    def update(self, **kwargs: object) -> int:
        """Reject queryset updates that would alter historical transitions.

        Raises:
            TransitionHistoryImmutableError: Always, because history is append-only.
        """
        raise TransitionHistoryImmutableError

    def delete(self) -> tuple[int, dict[str, int]]:
        """Reject queryset deletes that would remove historical transitions.

        Raises:
            TransitionHistoryImmutableError: Always, because history is append-only.
        """
        raise TransitionHistoryImmutableError

    def bulk_update(
        self,
        objs: list[CaseTransition],
        fields: list[str],
        batch_size: int | None = None,
    ) -> int:
        """Reject bulk updates that would alter historical transitions.

        Raises:
            TransitionHistoryImmutableError: Always, because history is append-only.
        """
        raise TransitionHistoryImmutableError

    def bulk_create(
        self,
        objs: list[CaseTransition],
        batch_size: int | None = None,
        ignore_conflicts: bool = False,
        update_conflicts: bool = False,
        update_fields: list[str] | None = None,
        unique_fields: list[str] | None = None,
    ) -> list[CaseTransition]:
        """Reject upsert bulk creates that would mutate existing transitions.

        Raises:
            TransitionHistoryImmutableError: When update_conflicts is requested.
        """
        if update_conflicts:
            raise TransitionHistoryImmutableError
        return super().bulk_create(
            objs,
            batch_size=batch_size,
            ignore_conflicts=ignore_conflicts,
            update_conflicts=update_conflicts,
            update_fields=update_fields,
            unique_fields=unique_fields,
        )


CaseTransitionManager = models.Manager.from_queryset(CaseTransitionQuerySet)


class CaseTransition(models.Model):
    """Append-only workflow step for a case, ordered by per-case sequence."""

    objects = CaseTransitionManager()

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(
        Case,
        on_delete=models.PROTECT,
        related_name="transitions",
        db_index=False,
    )
    sequence = models.PositiveIntegerField()
    from_status = models.CharField(
        max_length=16,
        choices=CaseStatus.choices,
        null=True,
        blank=True,
    )
    to_status = models.CharField(max_length=16, choices=CaseStatus.choices)
    actor = models.CharField(max_length=120)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Ordering, indexes, and constraints for transition history."""

        base_manager_name = "objects"
        ordering = ["sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["case", "sequence"],
                name="cases_transition_case_sequence_uniq",
            ),
            models.CheckConstraint(
                name="cases_transition_sequence_gte_1",
                condition=models.Q(sequence__gte=1),
            ),
            models.CheckConstraint(
                name="cases_transition_rejected_note_required",
                condition=~models.Q(to_status=CaseStatus.REJECTED)
                | models.Q(note__regex=r"[^[:space:]]"),
            ),
            models.CheckConstraint(
                name="cases_transition_from_status_valid",
                condition=models.Q(from_status__isnull=True)
                | models.Q(from_status__in=CaseStatus.values),
            ),
            models.CheckConstraint(
                name="cases_transition_to_status_valid",
                condition=models.Q(to_status__in=CaseStatus.values),
            ),
            models.CheckConstraint(
                name="cases_transition_note_max_len",
                condition=LessThanOrEqual(Length("note"), Value(MAX_NOTE_LENGTH)),
            ),
        ]

    def save(
        self,
        force_insert: bool = False,
        force_update: bool = False,
        using: str | None = None,
        update_fields: list[str] | None = None,
    ) -> None:
        """Insert new transition rows only; updates are forbidden.

        Raises:
            TransitionHistoryImmutableError: When attempting to update an existing row.
        """
        if not self._state.adding:
            raise TransitionHistoryImmutableError
        super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )

    def delete(
        self,
        using: str | None = None,
        keep_parents: bool = False,
    ) -> tuple[int, dict[str, int]]:
        """Reject deletion of historical transition rows.

        Raises:
            TransitionHistoryImmutableError: Always, because history is append-only.
        """
        raise TransitionHistoryImmutableError

    def __str__(self) -> str:
        """Return a concise label for admin listings."""
        return f"{self.case.case_number}#{self.sequence}"