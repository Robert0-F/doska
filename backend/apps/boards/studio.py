from django.contrib.auth import get_user_model
from django.db import transaction

from apps.accounts.models import Membership, Organization, Position
from apps.workflow.models import BoardField, Transition

from .audit import record_audit
from .card_ops import CardError
from .models import Board, BoardMember, Card, Column

User = get_user_model()

STARTER_COLUMNS = [
    ("Новые", "#6b778c"),
    ("В работе", "#579dff"),
    ("Готово", "#4bce97"),
]


def _organization(user):
    membership = user.memberships.select_related("organization").first()
    if membership is None:
        raise CardError("Вы не входите в организацию", "not_member", 403)
    return membership


def require_org_admin(user):
    membership = _organization(user)
    if not membership.is_admin:
        raise CardError("Это делает администратор организации", "forbidden", 403)
    return membership


@transaction.atomic
def create_board(*, user, title: str) -> Board:
    membership = require_org_admin(user)
    name = title.strip()
    if not name:
        raise CardError("Введите название доски")
    if len(name) > 200:
        raise CardError("Название доски слишком длинное")
    board = Board.objects.create(
        organization=membership.organization,
        title=name,
        background="#0b6f9a",
    )
    BoardMember.objects.create(board=board, user=user)
    for index, (column_name, color) in enumerate(STARTER_COLUMNS):
        Column.objects.create(board=board, name=column_name, color=color, position=index)
    record_audit(
        actor=user,
        organization=membership.organization,
        action="board_created",
        object_type="board",
        object_id=board.id,
        message=f"Создана доска «{board.title}»",
    )
    return board


@transaction.atomic
def set_board_member(*, actor, board: Board, user_id: int) -> BoardMember:
    try:
        user_id = int(user_id)
    except (TypeError, ValueError) as exc:
        raise CardError("Не выбран человек") from exc
    org = board.organization
    if not Membership.objects.filter(user=actor, organization=org, is_admin=True).exists():
        raise CardError("Состав доски меняет администратор", "forbidden", 403)
    if not Membership.objects.filter(user_id=user_id, organization=org).exists():
        raise CardError("Человек не из этой организации")
    member, created = BoardMember.objects.get_or_create(board=board, user_id=user_id)
    if created:
        person = member.user
        record_audit(
            actor=actor,
            organization=org,
            action="member_added",
            object_type="board",
            object_id=board.id,
            message=f"{person.display_name or person.username} добавлен на доску «{board.title}»",
            payload={"user_id": person.id},
        )
    return member


@transaction.atomic
def remove_board_member(*, actor, board: Board, user_id: int) -> None:
    if not Membership.objects.filter(user=actor, organization=board.organization, is_admin=True).exists():
        raise CardError("Состав доски меняет администратор", "forbidden", 403)
    member = BoardMember.objects.filter(board=board, user_id=user_id).select_related("user").first()
    if member is None:
        raise CardError("Участник не найден", "not_found", 404)
    if Membership.objects.filter(user_id=user_id, organization=board.organization, is_admin=True).exists():
        raise CardError("Администратора организации нельзя убрать с доски")
    person = member.user
    gone = person.id
    Card.assignees.through.objects.filter(card__column__board=board, user_id=gone).delete()
    def _without(raw) -> tuple[list[int], list[int]]:
        kept: list[int] = []
        original: list[int] = []
        for item in raw or []:
            try:
                user_id = int(item)
            except (TypeError, ValueError):
                continue
            original.append(user_id)
            if user_id != gone:
                kept.append(user_id)
        return original, kept

    previous_senders, senders = _without(board.archive_user_ids)
    previous_viewers, viewers = _without(board.archive_viewer_ids)
    if senders != previous_senders or viewers != previous_viewers:
        board.archive_user_ids = senders
        board.archive_viewer_ids = viewers
        board.save(update_fields=["archive_user_ids", "archive_viewer_ids"])
    for field in BoardField.objects.filter(board=board):
        editors = [item for item in field.editor_user_ids or [] if int(item) != gone]
        if editors != list(field.editor_user_ids or []):
            field.editor_user_ids = editors
            field.save(update_fields=["editor_user_ids"])
    for transition in Transition.objects.filter(board=board):
        allowed = [item for item in transition.allowed_user_ids or [] if int(item) != gone]
        approvals = [item for item in transition.approval_user_ids or [] if int(item) != gone]
        if not allowed:
            transition.delete()
            continue
        if allowed != list(transition.allowed_user_ids or []) or approvals != list(transition.approval_user_ids or []):
            transition.allowed_user_ids = allowed
            transition.approval_user_ids = approvals
            transition.save(update_fields=["allowed_user_ids", "approval_user_ids"])
    record_audit(
        actor=actor,
        organization=board.organization,
        action="member_removed",
        object_type="board",
        object_id=board.id,
        message=f"{person.display_name or person.username} убран с доски «{board.title}»",
        payload={"user_id": person.id},
    )
    member.delete()


@transaction.atomic
def create_position(*, actor, name: str) -> Position:
    membership = require_org_admin(actor)
    title = name.strip()
    if not title:
        raise CardError("Введите должность")
    if len(title) > 120:
        raise CardError("Название должности слишком длинное")
    if Position.objects.filter(organization=membership.organization, name=title).exists():
        raise CardError("Такая должность уже есть")
    position = Position.objects.create(organization=membership.organization, name=title)
    record_audit(
        actor=actor,
        organization=membership.organization,
        action="position_created",
        object_type="position",
        object_id=position.id,
        message=f"Создана должность «{position.name}»",
    )
    return position


@transaction.atomic
def remove_position(*, actor, position_id: int) -> None:
    membership = require_org_admin(actor)
    position = Position.objects.filter(pk=position_id, organization=membership.organization).first()
    if position is None:
        raise CardError("Должность не найдена", "not_found", 404)
    if position.people.exists():
        raise CardError("Эту должность ещё занимают люди")
    record_audit(
        actor=actor,
        organization=membership.organization,
        action="position_removed",
        object_type="position",
        object_id=position.id,
        message=f"Удалена должность «{position.name}»",
    )
    position.delete()


@transaction.atomic
def _fresh_user(*, organization, account: str, password: str, first: str, last: str, position: Position | None, is_admin: bool) -> User:
    login = account.strip()
    if not login or len(login) > 150:
        raise CardError("Введите логин")
    if Membership.objects.filter(organization=organization, account=login).exists():
        raise CardError("Такой логин уже есть в этой организации")
    if len(password) < 4:
        raise CardError("Пароль слишком короткий")
    username = f"{organization.id}:{login}"
    if User.objects.filter(username=username).exists():
        raise CardError("Такой логин уже есть")
    user = User.objects.create_user(
        username=username,
        password=password,
        first_name=first,
        last_name=last,
        display_name=f"{first} {last}".strip(),
        position=position,
    )
    Membership.objects.create(
        user=user,
        organization=organization,
        is_admin=is_admin,
        account=login,
    )
    return user


@transaction.atomic
def create_colleague(
    *,
    actor,
    first_name: str,
    last_name: str,
    username: str,
    password: str,
    position_id: int,
) -> User:
    membership = require_org_admin(actor)
    first = first_name.strip()
    last = last_name.strip()
    if not first:
        raise CardError("Введите имя")
    if not last:
        raise CardError("Введите фамилию")
    if len(first) > 150 or len(last) > 150:
        raise CardError("Имя или фамилия слишком длинные")
    try:
        position_id = int(position_id)
    except (TypeError, ValueError) as exc:
        raise CardError("Выберите должность") from exc
    position = Position.objects.filter(pk=position_id, organization=membership.organization).first()
    if position is None:
        raise CardError("Выберите должность")
    user = _fresh_user(
        organization=membership.organization,
        account=username,
        password=password,
        first=first,
        last=last,
        position=position,
        is_admin=False,
    )
    record_audit(
        actor=actor,
        organization=membership.organization,
        action="colleague_created",
        object_type="user",
        object_id=user.id,
        message=f"Создан сотрудник {user.display_name}, должность «{position.name}»",
        payload={"account": username.strip()},
    )
    return user


@transaction.atomic
def register_organization(
    *,
    name: str,
    first_name: str,
    last_name: str,
    position_name: str,
    account: str,
    password: str,
) -> tuple[Organization, User]:
    title = name.strip()
    first = first_name.strip()
    last = last_name.strip()
    job = position_name.strip()
    if not title:
        raise CardError("Введите название организации")
    if len(title) > 200:
        raise CardError("Название организации слишком длинное")
    if Organization.objects.filter(name=title).exists():
        raise CardError("Такая организация уже есть")
    if not first or not last:
        raise CardError("Введите имя и фамилию администратора")
    if not job:
        raise CardError("Введите должность администратора")
    if len(job) > 120:
        raise CardError("Название должности слишком длинное")
    organization = Organization.objects.create(name=title)
    position = Position.objects.create(organization=organization, name=job)
    user = _fresh_user(
        organization=organization,
        account=account,
        password=password,
        first=first,
        last=last,
        position=position,
        is_admin=True,
    )
    record_audit(
        actor=user,
        organization=organization,
        action="organization_registered",
        object_type="organization",
        object_id=organization.id,
        message=f"Зарегистрирована организация «{organization.name}», администратор {user.display_name}",
        payload={"account": account.strip()},
    )
    return organization, user
