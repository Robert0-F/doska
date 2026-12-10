from django.db.models import Prefetch

from apps.accounts.models import Membership
from apps.workflow.models import Approval, BoardField, Transition

from .models import Activity, Board, Card, CardFile, Checklist, ChecklistItem, Column, Comment


def user_brief(user) -> dict | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "position": user.position.name if getattr(user, "position_id", None) else "",
    }


def load_board(board_id: int) -> Board | None:
    checklist_items = ChecklistItem.objects.order_by("position", "id")
    checklists = Checklist.objects.order_by("position", "id").prefetch_related(
        Prefetch("items", queryset=checklist_items)
    )
    comments = Comment.objects.select_related("author").order_by("created_at", "id")
    activities = Activity.objects.select_related("actor").order_by("created_at", "id")
    approvals = Approval.objects.select_related("user").order_by("id")
    files = CardFile.objects.order_by("id")
    cards = Card.objects.order_by("position", "id").prefetch_related(
        "assignees",
        "labels",
        Prefetch("checklists", queryset=checklists),
        Prefetch("comments", queryset=comments),
        Prefetch("activities", queryset=activities),
        Prefetch("approvals", queryset=approvals),
        Prefetch("files", queryset=files),
    )
    columns = Column.objects.order_by("position", "id").prefetch_related(
        Prefetch("cards", queryset=cards)
    )
    return (
        Board.objects.select_related("organization")
        .prefetch_related(
            "members__user__position",
            "labels",
            Prefetch("fields", queryset=BoardField.objects.order_by("position", "id")),
            "transitions",
            Prefetch("columns", queryset=columns),
        )
        .filter(pk=board_id)
        .first()
    )


def _user_ids(raw) -> list[int]:
    cleaned: list[int] = []
    for item in raw or []:
        try:
            user_id = int(item)
        except (TypeError, ValueError):
            continue
        if user_id not in cleaned:
            cleaned.append(user_id)
    return cleaned


def serialize_board(board: Board, user) -> dict:
    is_admin = Membership.objects.filter(
        user=user,
        organization_id=board.organization_id,
        is_admin=True,
    ).exists()
    columns = list(board.columns.all())
    archive_user_ids = _user_ids(board.archive_user_ids)
    archive_viewer_ids = _user_ids(board.archive_viewer_ids)
    can_archive = bool(board.archive_enabled) and (is_admin or getattr(user, "id", None) in archive_user_ids)
    can_view_archive = is_admin or getattr(user, "id", None) in archive_viewer_ids
    archived: list[Card] = []
    column_payload = []
    for column in columns:
        live: list[Card] = []
        for card in column.cards.all():
            if card.archived_at is None:
                live.append(card)
            else:
                archived.append(card)
        column_payload.append({
            "id": column.id,
            "name": column.name,
            "position": column.position,
            "color": column.color,
            "cards": [_serialize_card(card) for card in live],
        })
    archived.sort(key=lambda card: (card.archived_at, card.id), reverse=True)
    position_of = {column.id: column.position for column in columns}
    transitions = sorted(
        board.transitions.all(),
        key=lambda item: (position_of.get(item.from_column_id, 0), position_of.get(item.to_column_id, 0), item.id),
    )
    return {
        "id": board.id,
        "title": board.title,
        "background": board.background,
        "organization": board.organization.name,
        "is_admin": is_admin,
        "archive_enabled": bool(board.archive_enabled),
        "archive_user_ids": archive_user_ids,
        "archive_viewer_ids": archive_viewer_ids,
        "can_archive": can_archive,
        "can_view_archive": can_view_archive,
        "archive": [_serialize_card(card) for card in archived] if can_view_archive else [],
        "members": [
            user_brief(member.user)
            for member in sorted(board.members.all(), key=lambda item: item.user_id)
        ],
        "labels": [
            {"id": label.id, "name": label.name, "color": label.color}
            for label in board.labels.all()
        ],
        "fields": [
            {
                "id": field.id,
                "key": field.key,
                "label": field.label,
                "field_type": field.field_type,
                "position": field.position,
                "editor_user_ids": [int(item) for item in (field.editor_user_ids or [])],
                "column_ids": list(field.column_ids or []),
                "unlock_conditions": list(field.unlock_conditions or []),
                "show_on_card": bool(field.show_on_card),
            }
            for field in board.fields.all()
        ],
        "columns": column_payload,
        "transitions": [
            {
                "id": transition.id,
                "from_column": transition.from_column_id,
                "to_column": transition.to_column_id,
                "allowed_user_ids": [int(item) for item in (transition.allowed_user_ids or [])],
                "require_comment": transition.require_comment,
                "required_fields": list(transition.required_fields or []),
                "conditions": list(transition.conditions or []),
                "approval_user_ids": [int(item) for item in (transition.approval_user_ids or [])],
            }
            for transition in transitions
        ],
    }


def _serialize_card(card: Card) -> dict:
    return {
        "id": card.id,
        "code": card.code,
        "title": card.title,
        "description": card.description,
        "position": card.position,
        "due_date": card.due_date.isoformat() if card.due_date else None,
        "created_at": card.created_at.isoformat() if card.created_at else None,
        "archived_at": card.archived_at.isoformat() if card.archived_at else None,
        "archived_column_name": card.archived_column_name or "",
        "field_values": card.field_values or {},
        "assignee_ids": [user.id for user in card.assignees.all()],
        "label_ids": [label.id for label in card.labels.all()],
        "checklists": [
            {
                "id": checklist.id,
                "title": checklist.title,
                "position": checklist.position,
                "items": [
                    {
                        "id": item.id,
                        "text": item.text,
                        "done": item.done,
                        "position": item.position,
                    }
                    for item in checklist.items.all()
                ],
            }
            for checklist in card.checklists.all()
        ],
        "comments": [
            {
                "id": comment.id,
                "body": comment.body,
                "created_at": comment.created_at.isoformat(),
                "author": user_brief(comment.author),
            }
            for comment in card.comments.all()
        ],
        "activities": [
            {
                "id": activity.id,
                "kind": activity.kind,
                "payload": activity.payload or {},
                "created_at": activity.created_at.isoformat(),
                "actor": user_brief(activity.actor),
            }
            for activity in card.activities.all()
        ],
        "files": [
            {
                "id": item.id,
                "field_key": item.field_key,
                "name": item.original_name,
                "size": item.size,
                "content_type": item.content_type,
            }
            for item in card.files.all()
        ],
        "approvals": [
            {
                "role": approval.role,
                "user_id": approval.user_id,
                "display_name": (
                    (approval.user.display_name or approval.user.username) if approval.user_id else ""
                ),
            }
            for approval in card.approvals.all()
        ],
    }
