"""Paginated list responses with relative next and previous links."""

from __future__ import annotations

from math import ceil
from typing import Any
from urllib.parse import urlencode

from rest_framework.pagination import PageNumberPagination
from rest_framework.request import Request
from rest_framework.response import Response

from cases.exceptions import InvalidFilterError

MIN_PAGE_SIZE = 1
MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 25


class CasePagination(PageNumberPagination):
    """Page-number pagination with validated page size and relative URLs."""

    page_size = DEFAULT_PAGE_SIZE
    page_size_query_param = "page_size"
    max_page_size = MAX_PAGE_SIZE

    def get_page_size(self, request: Request) -> int:
        """Validate optional page_size query values before paginating.

        Args:
            request: Incoming list request.

        Returns:
            Validated page size within the allowed inclusive range.

        Raises:
            InvalidFilterError: When page_size is not an integer in range.
        """
        raw_page_size = request.query_params.get(self.page_size_query_param)
        if raw_page_size is None or raw_page_size == "":
            return self.page_size
        try:
            page_size_value = int(raw_page_size)
        except ValueError as invalid:
            raise InvalidFilterError(
                "The page_size parameter must be an integer between 1 and 100.",
            ) from invalid
        if not MIN_PAGE_SIZE <= page_size_value <= MAX_PAGE_SIZE:
            raise InvalidFilterError(
                "The page_size parameter must be an integer between 1 and 100.",
            )
        return page_size_value

    def _relative_page_url(self, request: Request, page_number: int) -> str:
        """Build a path-only URL preserving non-page query parameters.

        Args:
            request: Incoming list request.
            page_number: Target page index.

        Returns:
            Relative path including query string, such as /api/cases/?page=2.
        """
        query_pairs: list[tuple[str, str]] = []
        for key, values in request.query_params.lists():
            if key == "page":
                continue
            for value in values:
                query_pairs.append((key, value))
        query_pairs.append(("page", str(page_number)))
        encoded_query = urlencode(query_pairs)
        return f"{request.path}?{encoded_query}"

    def get_next_link(self) -> str | None:
        """Return a relative URL for the next page when one exists.

        Returns:
            Path-only next link or None on the final page.
        """
        if not self.page.has_next():
            return None
        request = self.request
        if request is None:
            return None
        return self._relative_page_url(request, self.page.next_page_number())

    def get_previous_link(self) -> str | None:
        """Return a relative URL for the previous page when one exists.

        Returns:
            Path-only previous link or None on the first page.
        """
        if not self.page.has_previous():
            return None
        request = self.request
        if request is None:
            return None
        return self._relative_page_url(request, self.page.previous_page_number())

    def get_paginated_response(self, page_items: list[Any]) -> Response:
        """Wrap results in the API pagination envelope.

        Args:
            page_items: Serialized objects for the current page.

        Returns:
            Response including count, page metadata, links, and results.
        """
        total_count = self.page.paginator.count
        page_size = self.get_page_size(self.request)
        total_pages = ceil(total_count / page_size) if total_count else 0
        payload = {
            "count": total_count,
            "page": self.page.number,
            "page_size": page_size,
            "total_pages": total_pages,
            "next": self.get_next_link(),
            "previous": self.get_previous_link(),
            "results": page_items,
        }
        return Response(payload)