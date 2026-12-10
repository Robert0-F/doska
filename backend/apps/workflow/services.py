import math
import re

from django.db import transaction

from django.contrib.auth import get_user_model

from apps.accounts.models import Membership
from apps.boards.models import Activity, Board, BoardMember, Card, CardFile, ChecklistItem, Column, Comment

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


def person_name(user) -> str:
    full = f"{user.first_name} {user.last_name}".strip()
    return full or user.display_name or user.username


def _is_member(user, board: Board) -> bool:
    return BoardMember.objects.filter(board=board, user=user).exists()


def _is_org_admin(user, board: Board) -> bool:
    return Membership.objects.filter(
        user=user,
        organization_id=board.organization_id,
        is_admin=True,
    ).exists()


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
        elif field_type == FieldType.FILE:
            if not CardFile.objects.filter(card=card, field_key=key).exists():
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
        elif kind == "assignee_set":
            if not card.assignees.exists():
                reasons.append("нужен исполнитель")
        elif kind == "due_set":
            if not card.due_date:
                reasons.append("нужен срок")
        elif kind == "label_set":
            if not card.labels.exists():
                reasons.append("нужна метка")
        else:
            reasons.append("условие задано неверно")
    return reasons


def field_gate_reasons(card: Card, field: BoardField, user, fields: dict[str, BoardField]) -> list[str]:
    reasons: list[str] = []
    editors: list[int] = []
    for item in field.editor_user_ids or []:
        try:
            editors.append(int(item))
        except (TypeError, ValueError):
            continue
    if editors and (user is None or user.id not in editors):
        found = {
            person.id: person
            for person in get_user_model().objects.filter(id__in=editors)
        }
        names = ", ".join(person_name(found[item]) for item in editors if item in found)
        reasons.append(f"включит {names or 'сотрудник'}")
    stages = [int(item) for item in (field.column_ids or [])]
    if stages and card.column_id not in stages:
        from apps.boards.models import Column

        names = list(
            Column.objects.filter(id__in=stages).order_by("position", "id").values_list("name", flat=True)
        )
        if names:
            titled = ", ".join(f"«{name}»" for name in names)
            reasons.append(f"открывается в колонке {titled}")
        else:
            reasons.append("на этой стадии поле закрыто")
    for reason in condition_reasons(card, field.unlock_conditions, fields):
        if reason.startswith("включите "):
            reasons.append("сначала " + reason)
        else:
            reasons.append(reason)
    return reasons


def approval_reasons(card: Card, user_ids) -> list[str]:
    if not user_ids:
        return []
    wanted = []
    for item in user_ids:
        try:
            wanted.append(int(item))
        except (TypeError, ValueError):
            continue
    if not wanted:
        return []
    signed = set(
        Approval.objects.filter(card=card, user_id__in=wanted).values_list("user_id", flat=True)
    )
    missing = [item for item in wanted if item not in signed]
    if not missing:
        return []
    people = {
        user.id: (user.display_name or user.username)
        for user in get_user_model().objects.filter(id__in=missing)
    }
    names = ", ".join(people.get(item, "человек") for item in missing)
    return [f"не хватает подписи: {names}"]


def _clean_user_ids(raw, member_ids: set[int], *, empty_ok: bool) -> list[int]:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise WorkflowError("Некорректный список людей")
    cleaned: list[int] = []
    for item in raw:
        try:
            user_id = int(item)
        except (TypeError, ValueError) as exc:
            raise WorkflowError("Некорректный человек в списке") from exc
        if user_id not in member_ids:
            continue
        if user_id not in cleaned:
            cleaned.append(user_id)
    if not cleaned and not empty_ok:
        raise WorkflowError("Укажите хотя бы одного человека")
    return cleaned


def _clean_roles(raw, *, empty_ok: bool) -> list[str]:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise WorkflowError("Некорректный список ролей")
    if not raw and not empty_ok:
        raise WorkflowError("Укажите хотя бы одну роль")
    if any(role not in Role.values for role in raw):
        raise WorkflowError("Неизвестная роль")
    return list(dict.fromkeys(raw))


def _clean_column_ids(raw, column_ids: set[int]) -> list[int]:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise WorkflowError("Некорректный список стадий")
    cleaned: list[int] = []
    for item in raw:
        try:
            column_id = int(item)
        except (TypeError, ValueError) as exc:
            raise WorkflowError("Стадия поля указана неверно") from exc
        if column_id not in column_ids:
            continue
        if column_id not in cleaned:
            cleaned.append(column_id)
    return cleaned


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
        if kind in ("checklist_done", "assignee_set", "due_set", "label_set"):
            if not any(saved.get("type") == kind for saved in cleaned):
                cleaned.append({"type": kind})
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

    if card.archived_at is not None:
        raise MoveError("Заказ в архиве", "archived", 400)

    source = card.column
    board = source.board
    if to_column.board_id != board.id:
        raise MoveError("Колонка относится к другой доске", "foreign_column", 400)

    if not _is_member(user, board):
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

    if source.id != to_column.id and not _is_org_admin(user, board):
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
        allowed_ids = [int(item) for item in (transition.allowed_user_ids or [])]
        if user.id not in allowed_ids:
            raise MoveError(
                f"«{user.display_name or user.username}» нельзя перевести карточку из «{source.name}» в «{to_column.name}»",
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
        reasons.extend(approval_reasons(card, list(transition.approval_user_ids or [])))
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
        ids = list(
            source.cards.filter(archived_at__isnull=True).order_by("position", "id").values_list("id", flat=True)
        )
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
        for item in source.cards.filter(archived_at__isnull=True).order_by("position", "id").values_list("id", flat=True)
        if item != card.id
    ]
    dest_ids = list(
        to_column.cards.filter(archived_at__isnull=True).order_by("position", "id").values_list("id", flat=True)
    )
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
def replace_workflow(board: Board, fields_payload, transitions_payload, *, actor=None, archive=None) -> None:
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
        cleaned_fields.append(
            {
                "key": key,
                "label": label,
                "field_type": field_type,
                "position": index,
                "editor_user_ids": raw.get("editor_user_ids") or [],
                "column_ids": raw.get("column_ids") or [],
                "unlock_conditions": raw.get("unlock_conditions") or [],
                "show_on_card": bool(raw.get("show_on_card")),
            }
        )
    field_types = {item["key"]: item["field_type"] for item in cleaned_fields}
    column_ids = set(board.columns.values_list("id", flat=True))
    member_ids = set(board.members.values_list("user_id", flat=True))
    for item in cleaned_fields:
        item["editor_user_ids"] = _clean_user_ids(item["editor_user_ids"], member_ids, empty_ok=True)
        item["column_ids"] = _clean_column_ids(item["column_ids"], column_ids)
        item["unlock_conditions"] = _clean_conditions(item["unlock_conditions"], field_types)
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
            continue
        if (from_id, to_id) in seen_pairs:
            raise WorkflowError("Такой переход уже есть")
        seen_pairs.add((from_id, to_id))
        allowed_users = _clean_user_ids(raw.get("allowed_user_ids"), member_ids, empty_ok=False)
        approval_users = _clean_user_ids(raw.get("approval_user_ids"), member_ids, empty_ok=True)
        required = raw.get("required_fields") or []
        if not isinstance(required, list):
            raise WorkflowError("Некорректный список обязательных полей")
        for key in required:
            if key not in seen_keys:
                raise WorkflowError(f"Поле {key} не входит в схему карточки")
        cleaned_transitions.append(
            {
                "from_column_id": from_id,
                "to_column_id": to_id,
                "allowed_roles": [],
                "allowed_user_ids": allowed_users,
                "require_comment": bool(raw.get("require_comment")),
                "required_fields": list(dict.fromkeys(required)),
                "conditions": _clean_conditions(raw.get("conditions"), field_types),
                "approval_roles": [],
                "approval_user_ids": approval_users,
            }
        )

    existing = {field.key: field for field in board.fields.all()}
    dropped_file_keys = [
        key
        for key, field in existing.items()
        if field.field_type == FieldType.FILE
        and (
            key not in field_types
            or field_types[key] != FieldType.FILE
        )
    ]
    if dropped_file_keys:
        for stored_file in CardFile.objects.filter(card__column__board=board, field_key__in=dropped_file_keys):
            blob = stored_file.stored
            stored_file.delete()
            if blob:
                blob.delete(save=False)
    kept_keys = set(field_types)
    for card in Card.objects.filter(column__board=board):
        values = dict(card.field_values or {})
        if not any(key not in kept_keys for key in values):
            continue
        card.field_values = {key: value for key, value in values.items() if key in kept_keys}
        card.save(update_fields=["field_values"])
    for item in cleaned_fields:
        field = existing.get(item["key"])
        payload = {
            "label": item["label"],
            "field_type": item["field_type"],
            "position": item["position"],
            "editor_roles": [],
            "editor_user_ids": item["editor_user_ids"],
            "column_ids": item["column_ids"],
            "unlock_conditions": item["unlock_conditions"],
            "show_on_card": item["show_on_card"],
        }
        if field is None:
            BoardField.objects.create(board=board, key=item["key"], **payload)
        else:
            for attr, value in payload.items():
                setattr(field, attr, value)
            field.save(update_fields=list(payload))
    board.fields.exclude(key__in=seen_keys).delete()
    board.transitions.all().delete()
    Transition.objects.bulk_create(
        [Transition(board=board, **item) for item in cleaned_transitions]
    )
    if archive is not None:
        if not isinstance(archive, dict):
            raise WorkflowError("Архив передан неверно")
        board.archive_enabled = bool(archive.get("enabled"))
        board.archive_user_ids = _clean_user_ids(archive.get("user_ids"), member_ids, empty_ok=True)
        board.archive_viewer_ids = _clean_user_ids(archive.get("viewer_ids"), member_ids, empty_ok=True)
        board.save(update_fields=["archive_enabled", "archive_user_ids", "archive_viewer_ids"])
    if actor is not None:
        from apps.boards.audit import record_audit

        record_audit(
            actor=actor,
            organization=board.organization,
            action="workflow_saved",
            object_type="board",
            object_id=board.id,
            message=f"Сохранены правила доски «{board.title}»",
            payload={"fields": len(cleaned_fields), "transitions": len(cleaned_transitions)},
        )


@transaction.atomic
def approve_card(*, user, card_id: int) -> Card:
    try:
        card = Card.objects.select_for_update().select_related("column__board").get(pk=card_id)
    except Card.DoesNotExist as exc:
        raise MoveError("Карточка не найдена", "not_found", 404) from exc
    if card.archived_at is not None:
        raise MoveError("Заказ в архиве", "archived", 400)
    board = card.column.board
    if not _is_member(user, board):
        raise MoveError("Вы не участник этой доски", "not_member", 403)
    needed: set[int] = set()
    for transition in Transition.objects.filter(board=board, from_column=card.column):
        for item in transition.approval_user_ids or []:
            try:
                needed.add(int(item))
            except (TypeError, ValueError):
                continue
    if user.id not in needed:
        raise MoveError(
            "Вас нет в списке подписей из этой колонки",
            "approval_forbidden",
            403,
        )
    _approval, created = Approval.objects.get_or_create(
        card=card,
        user=user,
        defaults={"role": ""},
    )
    if created:
        Activity.objects.create(
            card=card,
            actor=user,
            kind=Activity.Kind.APPROVED,
            payload={"user_id": user.id, "name": user.display_name or user.username},
        )
    return card
