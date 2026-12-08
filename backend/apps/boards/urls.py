from django.urls import path

from apps.workflow.views import CardApproveView, CardMoveView, WorkflowView

from .views import (
    BoardDetailView,
    BoardListView,
    CardCreateView,
    CardDetailView,
    ChecklistCreateView,
    ChecklistItemCreateView,
    ChecklistItemDetailView,
    ColumnCreateView,
    ColumnDetailView,
    ColumnReorderView,
    CommentCreateView,
    LabelCreateView,
)

urlpatterns = [
    path("boards/", BoardListView.as_view()),
    path("boards/<int:board_id>/", BoardDetailView.as_view()),
    path("boards/<int:board_id>/columns/", ColumnCreateView.as_view()),
    path("boards/<int:board_id>/columns/reorder/", ColumnReorderView.as_view()),
    path("boards/<int:board_id>/cards/", CardCreateView.as_view()),
    path("boards/<int:board_id>/labels/", LabelCreateView.as_view()),
    path("boards/<int:board_id>/workflow/", WorkflowView.as_view()),
    path("columns/<int:column_id>/", ColumnDetailView.as_view()),
    path("cards/<int:card_id>/", CardDetailView.as_view()),
    path("cards/<int:card_id>/move/", CardMoveView.as_view()),
    path("cards/<int:card_id>/approve/", CardApproveView.as_view()),
    path("cards/<int:card_id>/comments/", CommentCreateView.as_view()),
    path("cards/<int:card_id>/checklists/", ChecklistCreateView.as_view()),
    path("checklists/<int:checklist_id>/items/", ChecklistItemCreateView.as_view()),
    path("checklist-items/<int:item_id>/", ChecklistItemDetailView.as_view()),
]
