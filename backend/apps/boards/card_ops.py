from datetime import date

from django.db import transaction
from django.db.models import Max

from apps.accounts.models import User
from apps.workflow.models import BoardField, FieldType

from .models import Activity, Board, Card, Checklist, ChecklistItem, Column, Comment, Label


class CardError(Exception):
    def __init__(self, message: str, code: str = "invalid", status: int = 400):
        self.message = message
        self.code = code
        self.status = status


def record(card: Card, actor, kind: str, payload: dict | None = None) -> None:
    Activity.objects.create(card=card, actor=actor, kind=kind, payload=payload or {})


def _board_of_column(column: Column) -> Board:
    return column.board


def create_column(board: Board, name: str) -> Column:
    title = name.strip()
    if not title:
        raise CardError("Введите название колонки")
    if len(title) > 160:
        raise CardError("Название колонки слишком длинное")
    last = board.columns.aggregate(max_position=Max("position"))["max_position"]
    return Column.objects.create(
        board=board,
        name=title,
        position=0 if last is None else last + 1,
    )


def rename_column(column: Column, name: str) -> None:
    title = name.strip()
    if not title:
        raise CardError("Введите название колонки")
    if len(title) > 160:
        raise CardError("Название колонки слишком длинное")
    column.name = title
    column.save(update_fields=["name"])


def delete_column(column: Column) -> None:
    if column.cards.exists():
        raise CardError("Сначала перенесите карточки из колонки")
    board = column.board
    column.delete()
    for index, item in enumerate(board.columns.order_by("position", "id")):
        if item.position != index:
            Column.objects.filter(pk=item.pk).update(position=index)


def reorder_columns(board: Board, ids: list) -> None:
    if not isinstance(ids, list):
        raise CardError("Передайте список колонок")
    try:
        ordered = [int(item) for item in ids]
    except (TypeError, ValueError) as exc:
        raise CardError("Некорректный список колонок") from exc
    existing = list(board.columns.order_by("position", "id").values_list("id", flat=True))
    if sorted(ordered) != sorted(existing) or len(ordered) != len(existing):
        raise CardError("Список колонок не совпадает с доской")
    for index, column_id in enumerate(ordered):
        Column.objects.filter(pk=column_id, board=board).update(position=index)


@transaction.atomic
def create_card(*, user, board: Board, column_id: int, title: str) -> Card:
    text = title.strip()
    if not text:
        raise CardError("Введите название карточки")
    if len(text) > 300:
        raise CardError("Название карточки слишком длинное")
    column = Column.objects.filter(pk=column_id, board=board).first()
    if column is None:
        raise CardError("Колонка не найдена", "not_found", 404)
    position = column.cards.count()
    card = Card.objects.create(
        column=column,
        title=text,
        position=position,
        created_by=user,
        code="pending",
    )
    card.code = f"ЗК-{card.id:04d}"
    card.save(update_fields=["code"])
    card.assignees.add(user)
    record(card, user, Activity.Kind.CREATED, {})
    record(card, user, Activity.Kind.ASSIGNED, {"assignee_ids": [user.id]})
    return card


def _normalize(field: BoardField, value):
    if field.field_type == FieldType.BOOLEAN:
        return bool(value)
    if field.field_type == FieldType.MONEY:
        if value in (None, ""):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise CardError(f"Поле «{field.label}» должно быть суммой") from exc
        if number < 0:
            raise CardError(f"Сумма в поле «{field.label}» не может быть отрицательной")
        return number
    if value is None:
        return ""
    return str(value)[:500]


@transaction.atomic
def update_card(*, user, card: Card, data: dict) -> None:
    board = card.column.board
    changed_parts: list[str] = []

    if "title" in data:
        title = str(data.get("title", "")).strip()
        if not title:
            raise CardError("Введите название карточки")
        if len(title) > 300:
            raise CardError("Название карточки слишком длинное")
        if title != card.title:
            card.title = title
            changed_parts.append("название")

    if "description" in data:
        description = str(data.get("description", ""))
        if len(description) > 20000:
            raise CardError("Описание слишком длинное")
        if description != card.description:
            card.description = description
            changed_parts.append("описание")

    if "due_date" in data:
        raw_due = data.get("due_date")
        if raw_due in (None, ""):
            due = None
        else:
            try:
                due = date.fromisoformat(str(raw_due))
            except ValueError as exc:
                raise CardError("Некорректный срок") from exc
        if due != card.due_date:
            card.due_date = due
            changed_parts.append("срок")

    if "field_values" in data:
        incoming = data.get("field_values")
        if not isinstance(incoming, dict):
            raise CardError("Поля карточки переданы неверно")
        fields = {field.key: field for field in board.fields.all()}
        merged = dict(card.field_values or {})
        labels: list[str] = []
        for key, value in incoming.items():
            field = fields.get(key)
            if field is None:
                continue
            normalized = _normalize(field, value)
            if merged.get(key) != normalized:
                merged[key] = normalized
                labels.append(field.label)
        if labels:
            card.field_values = merged
            record(card, user, Activity.Kind.FIELD_CHANGED, {"labels": labels})

    card.save()

    if "assignee_ids" in data:
        raw_ids = data.get("assignee_ids")
        if not isinstance(raw_ids, list):
            raise CardError("Список исполнителей передан неверно")
        try:
            ids = [int(item) for item in raw_ids]
        except (TypeError, ValueError) as exc:
            raise CardError("Список исполнителей передан неверно") from exc
        member_ids = set(
            board.members.filter(user_id__in=ids).values_list("user_id", flat=True)
        )
        if set(ids) != member_ids:
            raise CardError("Исполнителем можно назначить только участника доски")
        previous = set(card.assignees.values_list("id", flat=True))
        if previous != set(ids):
            card.assignees.set(ids)
            record(card, user, Activity.Kind.ASSIGNED, {"assignee_ids": ids})

    if "label_ids" in data:
        raw_ids = data.get("label_ids")
        if not isinstance(raw_ids, list):
            raise CardError("Список меток передан неверно")
        try:
            ids = [int(item) for item in raw_ids]
        except (TypeError, ValueError) as exc:
            raise CardError("Список меток передан неверно") from exc
        label_ids = set(board.labels.filter(id__in=ids).values_list("id", flat=True))
        if set(ids) != label_ids:
            raise CardError("Метка не принадлежит этой доске")
        previous = set(card.labels.values_list("id", flat=True))
        if previous != set(ids):
            card.labels.set(ids)
            changed_parts.append("метки")

    if changed_parts:
        record(card, user, Activity.Kind.UPDATED, {"parts": changed_parts})


def add_comment(*, user, card: Card, body: str) -> Comment:
    text = body.strip()
    if not text:
        raise CardError("Комментарий пустой")
    if len(text) > 5000:
        raise CardError("Комментарий слишком длинный")
    comment = Comment.objects.create(card=card, author=user, body=text)
    record(card, user, Activity.Kind.COMMENTED, {})
    return comment


def create_label(*, board: Board, name: str, color: str) -> Label:
    title = name.strip()
    if not title:
        raise CardError("Введите название метки")
    if len(title) > 80:
        raise CardError("Название метки слишком длинное")
    paint = color.strip() or "#0c66e4"
    if len(paint) > 20:
        raise CardError("Некорректный цвет метки")
    return Label.objects.create(board=board, name=title, color=paint)


def add_checklist(*, card: Card, title: str) -> Checklist:
    text = title.strip() or "Состав заказа"
    if len(text) > 200:
        raise CardError("Название списка слишком длинное")
    position = card.checklists.count()
    return Checklist.objects.create(card=card, title=text, position=position)


def add_checklist_item(*, checklist: Checklist, text: str) -> ChecklistItem:
    body = text.strip()
    if not body:
        raise CardError("Введите пункт")
    if len(body) > 300:
        raise CardError("Пункт слишком длинный")
    position = checklist.items.count()
    return ChecklistItem.objects.create(checklist=checklist, text=body, position=position)


def update_checklist_item(*, item: ChecklistItem, data: dict) -> None:
    fields = []
    if "text" in data:
        text = str(data.get("text", "")).strip()
        if not text:
            raise CardError("Введите пункт")
        if len(text) > 300:
            raise CardError("Пункт слишком длинный")
        item.text = text
        fields.append("text")
    if "done" in data:
        item.done = bool(data.get("done"))
        fields.append("done")
    if fields:
        item.save(update_fields=fields)


def board_for_card(card: Card) -> Board:
    return _board_of_column(card.column)


def get_user(user_id: int) -> User | None:
    return User.objects.filter(pk=user_id).first()
