"""HTTP views for clinical case list, detail, and transition endpoints."""

from __future__ import annotations

from uuid import UUID

from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from cases.exceptions import InvalidCaseIdError, InvalidFilterError
from cases.models import Case, CasePriority, CaseStatus
from cases.pagination import CasePagination
from cases.serializers import (
    CaseDetailSerializer,
    CaseSummarySerializer,
    CreateCaseSerializer,
    TransitionCaseSerializer,
    UpdateCaseSerializer,
)
from cases.services import (
    UNSET,
    CreateCaseInput,
    TransitionCaseInput,
    UpdateCaseInput,
    create_case,
    get_case,
    transition_case,
    update_case,
)


def _parse_case_id(case_id: str) -> UUID:
    """Parse a path UUID or raise a domain invalid identifier error.

    Args:
        case_id: Raw path segment from the URL pattern.

    Returns:
        Parsed UUID value.

    Raises:
        InvalidCaseIdError: When the segment is not a valid UUID string.
    """
    try:
        return UUID(case_id)
    except ValueError as invalid:
        raise InvalidCaseIdError() from invalid


def _parse_status_filter(raw_value: str | None) -> str | None:
    """Validate optional status query filter values.

    Args:
        raw_value: Raw query parameter value.

    Returns:
        Validated status string or None when unfiltered.

    Raises:
        InvalidFilterError: When the value is not a known status.
    """
    if raw_value is None or raw_value == "":
        return None
    if raw_value not in CaseStatus.values:
        raise InvalidFilterError("The status filter must be a valid case status.")
    return raw_value


def _parse_priority_filter(raw_value: str | None) -> str | None:
    """Validate optional priority query filter values.

    Args:
        raw_value: Raw query parameter value.

    Returns:
        Validated priority string or None when unfiltered.

    Raises:
        InvalidFilterError: When the value is not a known priority.
    """
    if raw_value is None or raw_value == "":
        return None
    if raw_value not in CasePriority.values:
        raise InvalidFilterError("The priority filter must be a valid case priority.")
    return raw_value


def _build_update_input(validated: dict[str, object]) -> UpdateCaseInput:
    """Map validated serializer output into an UpdateCaseInput dataclass.

    Args:
        validated: Serializer validated_data mapping.

    Returns:
        UpdateCaseInput with UNSET for omitted fields.
    """
    expected_version = validated.get("expected_version")
    return UpdateCaseInput(
        title=validated.get("title", UNSET),
        summary=validated.get("summary", UNSET),
        priority=validated.get("priority", UNSET),
        assigned_to=validated.get("assigned_to", UNSET),
        expected_version=expected_version if isinstance(expected_version, int) else None,
    )


class CaseListCreateView(APIView):
    """List cases with filters and pagination or create a new DRAFT case."""

    def get(self, request: Request) -> Response:
        """Return a paginated case summary list.

        Args:
            request: Incoming HTTP GET request.

        Returns:
            Paginated JSON list envelope.
        """
        status_filter = _parse_status_filter(request.query_params.get("status"))
        priority_filter = _parse_priority_filter(request.query_params.get("priority"))

        queryset = Case.objects.all()
        if status_filter is not None:
            queryset = queryset.filter(status=status_filter)
        if priority_filter is not None:
            queryset = queryset.filter(priority=priority_filter)

        paginator = CasePagination()
        page_rows = paginator.paginate_queryset(queryset, request)
        serializer = CaseSummarySerializer(page_rows, many=True)
        return paginator.get_paginated_response(serializer.data)

    def post(self, request: Request) -> Response:
        """Create a case through the domain service layer.

        Args:
            request: Incoming HTTP POST request.

        Returns:
            HTTP 201 with full case detail payload.
        """
        serializer = CreateCaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data
        case_input = CreateCaseInput(
            patient_ref=validated["patient_ref"],
            title=validated["title"],
            created_by=validated["created_by"],
            summary=validated.get("summary", ""),
            priority=validated.get("priority", CasePriority.MEDIUM),
            assigned_to=validated.get("assigned_to", ""),
        )
        created_case = create_case(case_input=case_input)
        response_body = CaseDetailSerializer(created_case).data
        return Response(response_body, status=status.HTTP_201_CREATED)


class CaseDetailUpdateView(APIView):
    """Retrieve case detail or apply metadata patches."""

    def get(self, request: Request, case_id: str) -> Response:
        """Return a single case with transition history.

        Args:
            request: Incoming HTTP GET request.
            case_id: UUID string path parameter.

        Returns:
            HTTP 200 case detail payload.
        """
        parsed_id = _parse_case_id(case_id)
        case = get_case(case_id=parsed_id)
        return Response(CaseDetailSerializer(case).data)

    def patch(self, request: Request, case_id: str) -> Response:
        """Apply allowlisted metadata updates for editable cases.

        Args:
            request: Incoming HTTP PATCH request.
            case_id: UUID string path parameter.

        Returns:
            HTTP 200 refreshed case detail payload.
        """
        parsed_id = _parse_case_id(case_id)
        serializer = UpdateCaseSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        update_input = _build_update_input(serializer.validated_data)
        updated_case = update_case(case_id=parsed_id, update_input=update_input)
        return Response(CaseDetailSerializer(updated_case).data)


class CaseTransitionCreateView(APIView):
    """Create workflow transitions for a case."""

    def post(self, request: Request, case_id: str) -> Response:
        """Apply a workflow transition and return refreshed detail.

        Args:
            request: Incoming HTTP POST request.
            case_id: UUID string path parameter.

        Returns:
            HTTP 200 case detail payload.
        """
        parsed_id = _parse_case_id(case_id)
        serializer = TransitionCaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data
        transition_input = TransitionCaseInput(
            to_status=validated["to_status"],
            actor=validated["actor"],
            note=validated.get("note", ""),
            expected_version=validated.get("expected_version"),
        )
        transitioned_case = transition_case(case_id=parsed_id, transition_input=transition_input)
        return Response(CaseDetailSerializer(transitioned_case).data)