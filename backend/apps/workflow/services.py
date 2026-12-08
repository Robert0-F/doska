import math
import re

from django.db import transaction

from apps.accounts.models import Role
from apps.boards.models import Activity, Board, BoardMember, Card, ChecklistItem, Column, Comment

from .models import Approval, BoardField, FieldType, Transition

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


class MoveError(Exception):
    def __init__(self, message: str, code: str = "forbidden", status: int = 403):
        self.message = message
        self.code = code
        self.status = status


class WorkflowError(Exception):
    def __init__(self, message: str, code: str = "invalid", status: int = 400):
        self.message = message
        self.code = code
        self.status = status


def _role(user, board: Board) -> str | None:
    return (
        BoardMember.objects.filter(board=board, user=user)
        .values_list("role", flat=True)
        .first()
    )


def _missing_fields(card: Card, keys: list, fields: dict[str, BoardField]) -> list[str]:
    values = card.field_values or {}
    missing: list[str] = []
    for key in keys:
        field = fields.get(key)
        label = field.label if field else key
        field_type = field.field_type if field else FieldType.TEXT
        value = values.get(key)
        if field_type == FieldType.BOOLEAN:
            if value is not True:
                missing.append(label)
        elif field_type == FieldType.MONEY:
            try:
                if value is None or value == "" or float(value) <= 0:
                    missing.append(label)
            except (TypeError, ValueError):
                missing.append(label)
        elif value is None or str(value).strip() == "":
            missing.append(label)
    return missing


def _renumber(column: Column, ordered_ids: list[int]) -> None:
    for index, card_id in enumerate(ordered_ids):
        Card.objects.filter(pk=card_id, column=column).update(position=index)


def _money_text(value) -> str:
    number = float(value)
    if number.is_integer():
        return f"{int(number):,}".replace(",", " ")
    return f"{number:,.2f}".replace(",", " ").replace(".", ",")


def _as_money(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _role_label(role: str) -> str:
    try:
        return str(Role(role).label)
    except ValueError:
        return role


def condition_reasons(card: Card, conditions, fields: dict[str, BoardField]) -> list[str]:
    values = card.field_values or {}
    reasons: list[str] = []
    for raw in conditions or []:
        if not isinstance(raw, dict):
            reasons.append("условие задано неверно")
            continue
        kind = raw.get("type")
        key = raw.get("field")
        field = fields.get(key) if isinstance(key, str) else None
        label = field.label if field else (key or "поле")
        if kind == "field_filled":
            if _missing_fields(card, [key], fields):
                reasons.append(f"заполните «{label}»")
        elif kind == "flag":
            if values.get(key) is not True:
                reasons.append(f"включите «{label}»")
        elif kind == "money_gt":
            amount = _as_money(values.get(key))
            threshold = raw.get("value")
            if amount is None or threshold is None or amount <= float(threshold):
                reasons.append(f"нужна сумма больше {_money_text(threshold or 0)}")
        elif kind == "money_lte":
            amount = _as_money(values.get(key))
            threshold = raw.get("value")
            if amount is None or threshold is None or amount > float(threshold):
                reasons.append(f"нужна сумма не больше {_money_text(threshold or 0)}")
        elif kind == "checklist_done":
            items = ChecklistItem.objects.filter(checklist__card_id=card.id)
            if not items.exists() or items.filter(done=False).exists():
                reasons.append("закройте все пункты чеклиста")
        else:
            reasons.append("условие задано неверно")
    return reasons


def approval_reasons(card: Card, roles) -> list[str]:
    if not roles:
        return []
    signed = set(Approval.objects.filter(card=card, role__in=list(roles)).values_list("role", flat=True))
    missing = [role for role in roles if role not in signed]
    if not missing:
        return []
    names = ", ".join(_role_label(role) for role in missing)
    return [f"не хватает подписи: {names}"]


def _clean_conditions(raw, field_types: dict[str, str]) -> list[dict]:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise WorkflowError("Некорректный список условий")
    cleaned: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            raise WorkflowError("Условие передано неверно")
        kind = item.get("type")
        if kind == "checklist_done":
            if not any(saved.get("type") == "checklist_done" for saved in cleaned):
                cleaned.append({"type": "checklist_done"})
            continue
        key = str(item.get("field") or "").strip()
        if key not in field_types:
            raise WorkflowError(f"Поле {key or 'пусто'} не входит в схему карточки")
        field_type = field_types[key]
        if kind == "field_filled":
            cleaned.append({"type": "field_filled", "field": key})
        elif kind == "flag":
            if field_type != FieldType.BOOLEAN:
                raise WorkflowError("Галочка ставится только на поле «да/нет»")
            cleaned.append({"type": "flag", "field": key})
        elif kind in ("money_gt", "money_lte"):
            if field_type != FieldType.MONEY:
                raise WorkflowError("Порог ставится только на поле суммы")
            try:
                value = float(item.get("value"))
            except (TypeError, ValueError) as exc:
                raise WorkflowError("У порога суммы должно быть число") from exc
            if not math.isfinite(value) or value < 0:
                raise WorkflowError("У порога суммы должно быть число")
            stored = int(value) if value.is_integer() else value
            cleaned.append({"type": kind, "field": key, "value": stored})
        else:
            raise WorkflowError("Неизвестное условие")
    return cleaned


@transaction.atomic
def move_card(*, user, card_id: int, to_column_id: int, position: int, comment: str = "") -> Card:
    try:
        card = Card.objects.select_for_update().select_related("column__board").get(pk=card_id)
    except Card.DoesNotExist as exc:
        raise MoveError("Карточка не найдена", "not_found", 404) from exc
    try:
        to_column = Column.objects.select_related("board").get(pk=to_column_id)
    except Column.DoesNotExist as exc:
        raise MoveError("Колонка не найдена", "not_found", 404) from exc

    source = card.column
    board = source.board
    if to_column.board_id != board.id:
        raise MoveError("Колонка относится к другой доске", "foreign_column", 400)

    role = _role(user, board)
    if role is None:
        raise MoveError("Вы не участник этой доски", "not_member", 403)

    try:
        index = int(position)
    except (TypeError, ValueError) as exc:
        raise MoveError("Некорректная позиция", "bad_position", 400) from exc
    if index < 0:
        index = 0

    note = (comment or "").strip()
    if len(note) > 5000:
        raise MoveError("Комментарий слишком длинный", "comment_too_long", 400)

    if source.id != to_column.id and role != Role.ADMIN:
        transition = (
            Transition.objects.filter(board=board, from_column=source, to_column=to_column)
            .first()
        )
        if transition is None:
            raise MoveError(
                f"Переход из «{source.name}» в «{to_column.name}» не настроен",
                "no_transition",
                403,
            )
        if role not in (transition.allowed_roles or []):
            raise MoveError(
                f"Роли «{Role(role).label}» нельзя перевести карточку из «{source.name}» в «{to_column.name}»",
                "role_forbidden",
                403,
            )
        fields = {field.key: field for field in BoardField.objects.filter(board=board)}
        missing = _missing_fields(card, list(transition.required_fields or []), fields)
        if missing:
            raise MoveError(
                "Чтобы перевести карточку, заполните: " + ", ".join(missing),
                "fields_required",
                400,
            )
        reasons = condition_reasons(card, transition.conditions, fields)
        reasons.extend(approval_reasons(card, list(transition.approval_roles or [])))
        if reasons:
            raise MoveError(
                "Стрелка закрыта: " + "; ".join(reasons),
                "arrow_closed",
                400,
            )
        if transition.require_comment and not note:
            raise MoveError(
                "Для этого перехода нужен комментарий",
                "comment_required",
                400,
            )

    if source.id == to_column.id:
        ids = list(source.cards.order_by("position", "id").values_list("id", flat=True))
        ids = [item for item in ids if item != card.id]
        index = min(index, len(ids))
        ids.insert(index, card.id)
        for order, item_id in enumerate(ids):
            Card.objects.filter(pk=item_id).update(position=order)
        card.refresh_from_db()
        return card

    Approval.objects.filter(card_id=card.id).delete()
    source_ids = [
        item
        for item in source.cards.order_by("position", "id").values_list("id", flat=True)
        if item != card.id
    ]
    dest_ids = list(to_column.cards.order_by("position", "id").values_list("id", flat=True))
    index = min(index, len(dest_ids))
    dest_ids.insert(index, card.id)
    for order, item_id in enumerate(source_ids):
        Card.objects.filter(pk=item_id).update(position=order)
    Card.objects.filter(pk=card.id).update(column=to_column, position=index)
    for order, item_id in enumerate(dest_ids):
        if item_id != card.id:
            Card.objects.filter(pk=item_id).update(position=order)

    record_payload = {
        "from_column_id": source.id,
        "from_column_name": source.name,
        "to_column_id": to_column.id,
        "to_column_name": to_column.name,
    }
    Activity.objects.create(
        card_id=card.id,
        actor=user,
        kind=Activity.Kind.MOVED,
        payload=record_payload,
    )
    if note:
        Comment.objects.create(card_id=card.id, author=user, body=note)
        Activity.objects.create(
            card_id=card.id,
            actor=user,
            kind=Activity.Kind.COMMENTED,
            payload={},
        )
    card.refresh_from_db()
    return card


@transaction.atomic
def replace_workflow(board: Board, fields_payload, transitions_payload) -> None:
    if not isinstance(fields_payload, list) or not isinstance(transitions_payload, list):
        raise WorkflowError("Некорректные правила")

    cleaned_fields = []
    seen_keys: list[str] = []
    for index, raw in enumerate(fields_payload):
        if not isinstance(raw, dict):
            raise WorkflowError("Поле схемы передано неверно")
        key = str(raw.get("key", "")).strip()
        label = str(raw.get("label", "")).strip()
        field_type = raw.get("field_type")
        if not KEY_RE.fullmatch(key):
            raise WorkflowError(f"Некорректный ключ поля: {key or 'пусто'}")
        if not label:
            raise WorkflowError("У поля должно быть название")
        if len(label) > 120:
            raise WorkflowError("Название поля слишком длинное")
        if field_type not in FieldType.values:
            raise WorkflowError("Неизвестный тип поля")
        if key in seen_keys:
            raise WorkflowError(f"Поле {key} повторяется")
        seen_keys.append(key)
        cleaned_fields.append((key, label, field_type, index))
    field_types = {key: field_type for key, _label, field_type, _position in cleaned_fields}

    column_ids = set(board.columns.values_list("id", flat=True))
    cleaned_transitions = []
    seen_pairs = set()
    for raw in transitions_payload:
        if not isinstance(raw, dict):
            raise WorkflowError("Переход передан неверно")
        try:
            from_id = int(raw.get("from_column"))
            to_id = int(raw.get("to_column"))
        except (TypeError, ValueError) as exc:
            raise WorkflowError("У перехода должны быть колонки") from exc
        if from_id == to_id:
            raise WorkflowError("Переход в ту же колонку не нужен — внутри колонки карточку просто переставляют")
        if from_id not in column_ids or to_id not in column_ids:
            raise WorkflowError("Колонка перехода не с этой доски")
        if (from_id, to_id) in seen_pairs:
            raise WorkflowError("Такой переход уже есть")
        seen_pairs.add((from_id, to_id))
        roles = raw.get("allowed_roles") or []
        if not isinstance(roles, list) or not roles:
            raise WorkflowError("У перехода должна быть хотя бы одна роль")
        if any(role not in Role.values for role in roles):
            raise WorkflowError("Неизвестная роль в переходе")
        required = raw.get("required_fields") or []
        if not isinstance(required, list):
            raise WorkflowError("Некорректный список обязательных полей")
        for key in required:
            if key not in seen_keys:
                raise WorkflowError(f"Поле {key} не входит в схему карточки")
        approvals = raw.get("approval_roles") or []
        if not isinstance(approvals, list):
            raise WorkflowError("Некорректный список подписей")
        if any(role not in Role.values for role in approvals):
            raise WorkflowError("Неизвестная роль подписи")
        cleaned_transitions.append(
            {
                "from_column_id": from_id,
                "to_column_id": to_id,
                "allowed_roles": list(dict.fromkeys(roles)),
                "require_comment": bool(raw.get("require_comment")),
                "required_fields": list(dict.fromkeys(required)),
                "conditions": _clean_conditions(raw.get("conditions"), field_types),
                "approval_roles": list(dict.fromkeys(approvals)),
            }
        )

    existing = {field.key: field for field in board.fields.all()}
    for key, label, field_type, position in cleaned_fields:
        field = existing.get(key)
        if field is None:
            BoardField.objects.create(
                board=board,
                key=key,
                label=label,
                field_type=field_type,
                position=position,
            )
        else:
            field.label = label
            field.field_type = field_type
            field.position = position
            field.save(update_fields=["label", "field_type", "position"])
    board.fields.exclude(key__in=seen_keys).delete()
    board.transitions.all().delete()
    Transition.objects.bulk_create(
        [Transition(board=board, **item) for item in cleaned_transitions]
    )


@transaction.atomic
def approve_card(*, user, card_id: int) -> Card:
    try:
        card = Card.objects.select_for_update().select_related("column__board").get(pk=card_id)
    except Card.DoesNotExist as exc:
        raise MoveError("Карточка не найдена", "not_found", 404) from exc
    board = card.column.board
    role = _role(user, board)
    if role is None:
        raise MoveError("Вы не участник этой доски", "not_member", 403)
    needed: set[str] = set()
    for transition in Transition.objects.filter(board=board, from_column=card.column):
        needed.update(transition.approval_roles or [])
    if role not in needed:
        raise MoveError(
            "Ваша роль не подписывает стрелки из этой колонки",
            "approval_forbidden",
            403,
        )
    _approval, created = Approval.objects.get_or_create(
        card=card,
        role=role,
        defaults={"user": user},
    )
    if created:
        Activity.objects.create(
            card=card,
            actor=user,
            kind=Activity.Kind.APPROVED,
            payload={"role": role},
        )
    return card
