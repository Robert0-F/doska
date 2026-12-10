from django.db import transaction

from apps.workflow.models import BoardField, FieldType
from apps.workflow.services import field_gate_reasons

from .audit import record_audit
from .card_ops import CardError, refuse_archived
from .models import Card, CardFile

MAX_BYTES = 15 * 1024 * 1024
ALLOWED = {
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}


def _field_for_upload(card: Card, field_key: str) -> BoardField:
    field = BoardField.objects.filter(board_id=card.column.board_id, key=field_key).first()
    if field is None or field.field_type != FieldType.FILE:
        raise CardError("Это поле не принимает файлы")
    return field


def _guard(user, card: Card, field: BoardField) -> None:
    fields = {item.key: item for item in card.column.board.fields.all()}
    reasons = field_gate_reasons(card, field, user, fields)
    if reasons:
        raise CardError(
            f"Поле «{field.label}» закрыто: " + "; ".join(reasons),
            "field_locked",
            400,
        )


@transaction.atomic
def add_card_file(*, user, card: Card, field_key: str, upload) -> CardFile:
    refuse_archived(card)
    if upload is None:
        raise CardError("Файл не выбран")
    name = str(getattr(upload, "name", "") or "")
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix not in ALLOWED:
        raise CardError("Можно прикрепить Word, Excel, PDF, PNG или JPEG")
    size = int(getattr(upload, "size", 0) or 0)
    if size <= 0 or size > MAX_BYTES:
        raise CardError("Файл должен быть не больше 15 МБ")
    field = _field_for_upload(card, field_key)
    _guard(user, card, field)
    stored = CardFile.objects.create(
        card=card,
        field_key=field.key,
        stored=upload,
        original_name=name[:255],
        content_type=ALLOWED[suffix],
        size=size,
        uploaded_by=user,
    )
    record_audit(
        actor=user,
        organization=card.column.board.organization,
        action="file_uploaded",
        object_type="card",
        object_id=card.id,
        message=f"К карточке {card.code} прикреплён файл «{stored.original_name}»",
        payload={"file_id": stored.id, "field": field.key},
    )
    return stored


@transaction.atomic
def remove_card_file(*, user, card_file: CardFile) -> None:
    card = card_file.card
    refuse_archived(card)
    field = _field_for_upload(card, card_file.field_key)
    _guard(user, card, field)
    record_audit(
        actor=user,
        organization=card.column.board.organization,
        action="file_deleted",
        object_type="card",
        object_id=card.id,
        message=f"С карточки {card.code} удалён файл «{card_file.original_name}»",
        payload={"file_id": card_file.id, "field": card_file.field_key},
    )
    stored = card_file.stored
    card_file.delete()
    if stored:
        stored.delete(save=False)
