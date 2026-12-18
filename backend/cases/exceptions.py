"""Domain exceptions for clinical case workflow operations."""

from __future__ import annotations


class CaseServiceError(Exception):
    """Base exception for predictable case service failures."""

    def __init__(self, *, error_code: str, detail: str, http_status: int) -> None:
        """Store stable API error metadata on the exception instance.

        Args:
            error_code: Machine-readable error identifier for API clients.
            detail: Human-readable explanation safe to return to callers.
            http_status: HTTP status code that maps to this failure.
        """
        super().__init__(detail)
        self.error_code = error_code
        self.detail = detail
        self.http_status = http_status


class CaseNotFoundError(CaseServiceError):
    """Raised when a case identifier does not match an existing row."""

    def __init__(self) -> None:
        """Initialize a not-found error with stable response fields."""
        super().__init__(
            error_code="CASE_NOT_FOUND",
            detail="The requested case was not found.",
            http_status=404,
        )


class InvalidCaseIdError(CaseServiceError):
    """Raised when a path segment is not a valid UUID."""

    def __init__(self) -> None:
        """Initialize an invalid identifier error with stable response fields."""
        super().__init__(
            error_code="INVALID_CASE_ID",
            detail="The case identifier is not a valid UUID.",
            http_status=400,
        )


class InvalidTransitionError(CaseServiceError):
    """Raised when a workflow transition is not allowed from the current status."""

    def __init__(self) -> None:
        """Initialize an invalid transition error with stable response fields."""
        super().__init__(
            error_code="INVALID_TRANSITION",
            detail="The requested status transition is not allowed.",
            http_status=409,
        )


class RejectionNoteRequiredError(CaseServiceError):
    """Raised when rejecting a case without a non-whitespace note."""

    def __init__(self) -> None:
        """Initialize a rejection note error with stable response fields."""
        super().__init__(
            error_code="REJECTION_NOTE_REQUIRED",
            detail="A non-empty note is required when rejecting a case.",
            http_status=400,
        )


class CaseNotEditableError(CaseServiceError):
    """Raised when metadata edits are attempted outside editable statuses."""

    def __init__(self) -> None:
        """Initialize a not-editable error with stable response fields."""
        super().__init__(
            error_code="CASE_NOT_EDITABLE",
            detail="Case metadata cannot be edited in the current status.",
            http_status=409,
        )


class VersionConflictError(CaseServiceError):
    """Raised when optimistic concurrency check fails."""

    def __init__(self) -> None:
        """Initialize a version conflict error with stable response fields."""
        super().__init__(
            error_code="VERSION_CONFLICT",
            detail="The case was modified by another request. Refresh and retry.",
            http_status=409,
        )


class InvalidFilterError(CaseServiceError):
    """Raised when query string filters or pagination parameters are invalid."""

    def __init__(self, detail: str) -> None:
        """Initialize a filter error with a caller-safe detail message.

        Args:
            detail: Explanation of the invalid filter without echoing user input.
        """
        super().__init__(
            error_code="INVALID_FILTER",
            detail=detail,
            http_status=400,
        )


class ReadOnlyFieldError(CaseServiceError):
    """Raised when a client submits a field that cannot be changed."""

    def __init__(self, *, error_code: str, detail: str) -> None:
        """Initialize a read-only field error with a specific error code.

        Args:
            error_code: Machine-readable code such as STATUS_READ_ONLY.
            detail: Human-readable explanation without echoing submitted values.
        """
        super().__init__(
            error_code=error_code,
            detail=detail,
            http_status=400,
        )


class EmptyUpdateError(CaseServiceError):
    """Raised when a PATCH request omits all mutable fields."""

    def __init__(self) -> None:
        """Initialize an empty update error with stable response fields."""
        super().__init__(
            error_code="EMPTY_UPDATE",
            detail="At least one editable field must be provided.",
            http_status=400,
        )


class TransitionHistoryImmutableError(Exception):
    """Raised when append-only transition history is mutated outside services."""