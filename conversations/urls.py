from django.urls import path

from . import views

app_name = "conversations"

urlpatterns = [
    path(
        "conversations/<uuid:conversation_id>/summary/",
        views.SummaryView.as_view(),
        name="summary",
    ),
    path(
        "conversations/<uuid:conversation_id>/summary/approve/",
        views.ApproveSummaryView.as_view(),
        name="summary-approve",
    ),
]
