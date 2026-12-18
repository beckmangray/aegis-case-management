"""URL routes for the clinical cases API."""

from __future__ import annotations

from django.urls import path

from cases.views import CaseDetailUpdateView, CaseListCreateView, CaseTransitionCreateView

urlpatterns = [
    path("cases/", CaseListCreateView.as_view(), name="case-list-create"),
    path("cases/<str:case_id>/", CaseDetailUpdateView.as_view(), name="case-detail-update"),
    path(
        "cases/<str:case_id>/transitions/",
        CaseTransitionCreateView.as_view(),
        name="case-transition-create",
    ),
]