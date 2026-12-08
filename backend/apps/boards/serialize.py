from django.db.models import Prefetch

from apps.workflow.models import Approval, BoardField, Transition

from .models import Activity, Board, Card, Checklist, ChecklistItem, Column, Comment


def user_brief(user) -> dict | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
    }


def load_board(board_id: int) -> Board | None:
    checklist_items = ChecklistItem.objects.order_by("position", "id")
    checklists = Checklist.objects.order_by("position", "id").prefetch_related(
        Prefetch("items", queryset=checklist_items)
    )
    comments = Comment.objects.select_related("author").order_by("created_at", "id")
    activities = Activity.objects.select_related("actor").order_by("created_at", "id")
    approvals = Approval.objects.select_related("user").order_by("id")
    cards = Card.objects.order_by("position", "id").prefetch_related(
        "assignees",
        "labels",
        Prefetch("checklists", queryset=checklists),
        Prefetch("comments", queryset=comments),
        Prefetch("activities", queryset=activities),
        Prefetch("approvals", queryset=approvals),
    )
    columns = Column.objects.order_by("position", "id").prefetch_related(
        Prefetch("cards", queryset=cards)
    )
    return (
        Board.objects.select_related("organization")
        .prefetch_related(
            "members__user",
            "labels",
            Prefetch("fields", queryset=BoardField.objects.order_by("position", "id")),
            "transitions",
            Prefetch("columns", queryset=columns),
        )
        .filter(pk=board_id)
        .first()
    )


def serialize_board(board: Board, user) -> dict:
    role_by_user = {member.user_id: member.role for member in board.members.all()}
    my_role = role_by_user.get(user.id)
    columns = list(board.columns.all())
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
        "my_role": my_role,
        "members": [
            {
                **user_brief(member.user),
                "role": member.role,
            }
            for member in sorted(board.members.all(), key=lambda item: (item.role, item.user_id))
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
            }
            for field in board.fields.all()
        ],
        "columns": [_serialize_column(column) for column in columns],
        "transitions": [
            {
                "id": transition.id,
                "from_column": transition.from_column_id,
                "to_column": transition.to_column_id,
                "allowed_roles": list(transition.allowed_roles or []),
                "require_comment": transition.require_comment,
                "required_fields": list(transition.required_fields or []),
                "conditions": list(transition.conditions or []),
                "approval_roles": list(transition.approval_roles or []),
            }
            for transition in transitions
        ],
    }


def _serialize_column(column: Column) -> dict:
    return {
        "id": column.id,
        "name": column.name,
        "position": column.position,
        "color": column.color,
        "cards": [_serialize_card(card) for card in column.cards.all()],
    }


def _serialize_card(card: Card) -> dict:
    return {
        "id": card.id,
        "code": card.code,
        "title": card.title,
        "description": card.description,
        "position": card.position,
        "due_date": card.due_date.isoformat() if card.due_date else None,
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
