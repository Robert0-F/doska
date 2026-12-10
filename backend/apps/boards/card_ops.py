from datetime import date

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.accounts.models import Membership, User
from apps.workflow.models import BoardField, FieldType
from apps.workflow.services import field_gate_reasons

from .audit import record_audit
from .models import Activity, Board, Card, Checklist, ChecklistItem, Column, Comment, Label


class CardError(Exception):
    def __init__(self, message: str, code: str = "invalid", status: int = 400):
        self.message = message
        self.code = code
        self.status = status


def record(card: Card, actor, kind: str, payload: dict | None = None) -> None:
    Activity.objects.create(card=card, actor=actor, kind=kind, payload=payload or {})


def refuse_archived(card: Card) -> None:
    if card.archived_at is not None:
        raise CardError("Заказ в архиве", "archived", 400)


def last_column(board: Board) -> Column | None:
    return board.columns.order_by("-position", "-id").first()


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


def _int_ids(raw) -> list[int]:
    cleaned: list[int] = []
    for item in raw or []:
        try:
            cleaned.append(int(item))
        except (TypeError, ValueError):
            continue
    return cleaned


@transaction.atomic
def delete_column(column: Column) -> None:
    if column.cards.filter(archived_at__isnull=True).exists():
        raise CardError("Сначала перенесите карточки из колонки")
    board = column.board
    if board.columns.count() <= 1:
        raise CardError("На доске должна остаться хотя бы одна колонка")
    keeper = board.columns.exclude(pk=column.pk).order_by("position", "id").first()
    if keeper is not None:
        column.cards.filter(archived_at__isnull=False).update(column=keeper)
    gone = column.id
    for field in board.fields.all():
        stages = [item for item in _int_ids(field.column_ids) if item != gone]
        if stages != _int_ids(field.column_ids):
            field.column_ids = stages
            field.save(update_fields=["column_ids"])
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
    position = column.cards.filter(archived_at__isnull=True).count()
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
    refuse_archived(card)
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
            if field is None or field.field_type == FieldType.FILE:
                continue
            normalized = _normalize(field, value)
            if merged.get(key) != normalized:
                reasons = field_gate_reasons(card, field, user, fields)
                if reasons:
                    raise CardError(
                        f"Поле «{field.label}» закрыто: " + "; ".join(reasons),
                        "field_locked",
                        400,
                    )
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
    refuse_archived(card)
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
    refuse_archived(card)
    text = title.strip() or "Состав заказа"
    if len(text) > 200:
        raise CardError("Название списка слишком длинное")
    position = card.checklists.count()
    return Checklist.objects.create(card=card, title=text, position=position)


def add_checklist_item(*, checklist: Checklist, text: str) -> ChecklistItem:
    refuse_archived(checklist.card)
    body = text.strip()
    if not body:
        raise CardError("Введите пункт")
    if len(body) > 300:
        raise CardError("Пункт слишком длинный")
    position = checklist.items.count()
    return ChecklistItem.objects.create(checklist=checklist, text=body, position=position)


def update_checklist_item(*, item: ChecklistItem, data: dict) -> None:
    refuse_archived(item.checklist.card)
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


def _id_list(raw) -> list[int]:
    cleaned: list[int] = []
    for item in raw or []:
        try:
            user_id = int(item)
        except (TypeError, ValueError):
            continue
        if user_id not in cleaned:
            cleaned.append(user_id)
    return cleaned


@transaction.atomic
def archive_card(*, user, card: Card) -> Card:
    card = Card.objects.select_for_update().select_related("column__board").get(pk=card.pk)
    if card.archived_at is not None:
        raise CardError("Заказ уже в архиве", "archived", 400)
    board = card.column.board
    if not Membership.objects.filter(user=user, organization=board.organization).exists():
        raise CardError("Вы не в этой организации", "forbidden", 403)
    if not board.archive_enabled:
        raise CardError("Архив с последней стадии выключен")
    final = last_column(board)
    if final is None or card.column_id != final.id:
        name = final.name if final is not None else ""
        raise CardError(f"В архив уходит заказ только с последней стадии «{name}»")
    allowed = _id_list(board.archive_user_ids)
    is_admin = Membership.objects.filter(
        user=user, organization=board.organization, is_admin=True
    ).exists()
    if not is_admin and user.id not in allowed:
        raise CardError("Отправить в архив может только тот, кого указал администратор", "forbidden", 403)
    column_name = card.column.name
    card.archived_at = timezone.now()
    card.archived_by = user
    card.archived_column_name = column_name
    card.save(update_fields=["archived_at", "archived_by", "archived_column_name", "updated_at"])
    record(card, user, Activity.Kind.ARCHIVED, {"column_name": column_name})
    record_audit(
        actor=user,
        organization=board.organization,
        action="card_archived",
        object_type="card",
        object_id=card.id,
        message=f"{card.code} отправлен в архив из «{column_name}»",
        payload={"column": column_name},
    )
    return card
