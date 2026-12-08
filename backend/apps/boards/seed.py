from datetime import date

from apps.accounts.models import Membership, Organization, Role, User
from apps.boards.models import Activity, Board, BoardMember, Card, Checklist, ChecklistItem, Column, Comment, Label
from apps.workflow.models import BoardField, Transition


DEMO_PASSWORD = "demo"
ORG_NAME = "Завод"

USERS = [
    ("admin", "Администратор", Role.ADMIN, True),
    ("warehouse", "Склад", Role.WAREHOUSE, False),
    ("plant_director", "Директор завода", Role.PLANT_DIRECTOR, False),
    ("director", "Директор", Role.DIRECTOR, False),
    ("accountant", "Бухгалтер", Role.ACCOUNTANT, False),
    ("worker", "Работник", Role.WORKER, False),
]

COLUMNS = [
    ("Заявка поступила", "#6b778c"),
    ("Проверка склада", "#579dff"),
    ("Подтверждение деталей", "#f5cd47"),
    ("Согласование бюджета", "#e2b203"),
    ("В производстве", "#4bce97"),
    ("Закрывающие документы", "#9f8fef"),
    ("Заказ закрыт", "#8c9bab"),
]

STAGE_OWNER = [
    Role.WAREHOUSE,
    Role.WAREHOUSE,
    Role.PLANT_DIRECTOR,
    Role.DIRECTOR,
    Role.WORKER,
    Role.ACCOUNTANT,
    Role.ACCOUNTANT,
]


def _user(username: str, display_name: str, staff: bool) -> User:
    user, _created = User.objects.get_or_create(
        username=username,
        defaults={"display_name": display_name},
    )
    user.display_name = display_name
    user.is_staff = staff
    user.is_superuser = staff
    user.set_password(DEMO_PASSWORD)
    user.save()
    return user


def _card(column, code, title, description, values, assignees, labels, due=None, created_by=None):
    card = Card.objects.create(
        column=column,
        code=code,
        title=title,
        description=description,
        position=column.cards.count(),
        due_date=due,
        field_values=values,
        created_by=created_by,
    )
    if assignees:
        card.assignees.set(assignees)
    if labels:
        card.labels.set(labels)
    Activity.objects.create(card=card, actor=created_by, kind=Activity.Kind.CREATED, payload={})
    return card


def _comment(card, author, body):
    Comment.objects.create(card=card, author=author, body=body)
    Activity.objects.create(card=card, actor=author, kind=Activity.Kind.COMMENTED, payload={})


def seed_demo() -> Board:
    Organization.objects.filter(name=ORG_NAME).delete()
    people = {
        username: _user(username, display_name, staff)
        for username, display_name, _role, staff in USERS
    }
    organization = Organization.objects.create(name=ORG_NAME)
    for username, _display_name, role, _staff in USERS:
        Membership.objects.create(
            user=people[username],
            organization=organization,
            role=role,
        )

    board = Board.objects.create(
        organization=organization,
        title="Заказы в производство",
        background="#0b6f9a",
    )
    for username, _display_name, role, _staff in USERS:
        BoardMember.objects.create(board=board, user=people[username], role=role)

    columns = [
        Column.objects.create(board=board, name=name, color=color, position=index)
        for index, (name, color) in enumerate(COLUMNS)
    ]

    BoardField.objects.bulk_create(
        [
            BoardField(board=board, key="customer", label="Заказчик", field_type="text", position=0),
            BoardField(board=board, key="amount", label="Сумма", field_type="money", position=1),
            BoardField(
                board=board,
                key="parts_confirmed",
                label="Детали подтверждены",
                field_type="boolean",
                position=2,
            ),
            BoardField(
                board=board,
                key="budget_approved",
                label="Бюджет согласован",
                field_type="boolean",
                position=3,
            ),
        ]
    )

    def link(start, finish, roles, *, comment=False, required=None, conditions=None, approvals=None):
        return Transition(
            board=board,
            from_column=columns[start],
            to_column=columns[finish],
            allowed_roles=roles,
            require_comment=comment,
            required_fields=required or [],
            conditions=conditions or [],
            approval_roles=approvals or [],
        )

    small = [{"type": "money_lte", "field": "amount", "value": 500000}]
    large = [{"type": "money_gt", "field": "amount", "value": 500000}]
    transitions = [
        link(0, 1, [Role.WAREHOUSE]),
        link(1, 2, [Role.WAREHOUSE]),
        link(2, 3, [Role.PLANT_DIRECTOR], required=["parts_confirmed"], conditions=large),
        link(2, 4, [Role.PLANT_DIRECTOR], required=["parts_confirmed"], conditions=small),
        link(
            3,
            4,
            [Role.DIRECTOR, Role.PLANT_DIRECTOR],
            approvals=[Role.PLANT_DIRECTOR, Role.DIRECTOR],
        ),
        link(4, 5, [Role.WORKER]),
        link(5, 6, [Role.ACCOUNTANT], comment=True),
    ]
    for index in range(1, len(columns)):
        transitions.append(link(index, index - 1, [STAGE_OWNER[index]], comment=True))
    Transition.objects.bulk_create(transitions)

    urgent = Label.objects.create(board=board, name="Срочно", color="#c9372c")
    metal = Label.objects.create(board=board, name="Металл", color="#c27c0e")
    series = Label.objects.create(board=board, name="Серия", color="#0c66e4")

    warehouse = people["warehouse"]
    plant = people["plant_director"]
    director = people["director"]
    worker = people["worker"]
    accountant = people["accountant"]

    _card(
        columns[0],
        "ЗК-1042",
        "Корпус редуктора, партия 40 шт",
        "Заявка с площадки. Нужно принять её на склад и передать в проверку перед производством.",
        {"customer": "ООО «Северсталь»", "amount": 1280000},
        [warehouse],
        [urgent],
        due=date(2026, 12, 18),
        created_by=warehouse,
    )
    _card(
        columns[2],
        "ЗК-1060",
        "Болты М12, дозаказ",
        "Мелкий заказ: детали подтверждены, сумма ниже порога. Короткий путь в производство открыт, в бюджет — нет.",
        {"customer": "ООО «Крепёж»", "amount": 86000, "parts_confirmed": True},
        [warehouse],
        [],
        created_by=warehouse,
    )
    _card(
        columns[1],
        "ЗК-1048",
        "Вал приводной",
        "Склад зафиксировал, что заявка пришла. Идёт сверка остатка перед передачей на подтверждение деталей.",
        {"customer": "ООО «Мотор»", "amount": 640000},
        [warehouse],
        [],
        created_by=warehouse,
    )
    parts = _card(
        columns[2],
        "ЗК-1055",
        "Комплект фланцев",
        "Производство ждёт подтверждение директора завода: нужные фланцы есть на складе.",
        {
            "customer": "АО «Нева-Маш»",
            "amount": 310000,
            "parts_confirmed": False,
            "budget_approved": False,
        },
        [plant],
        [metal],
        due=date(2026, 12, 15),
        created_by=warehouse,
    )
    _comment(parts, warehouse, "Заявку приняли, отдали на подтверждение деталей.")

    frame = _card(
        columns[2],
        "ЗК-1033",
        "Рама конвейера",
        "Крупный заказ. Пока детали не подтверждены, обе стрелки закрыты. После подтверждения в производство напрямую всё равно нельзя — только в бюджет.",
        {
            "customer": "ООО «ЛенКонвейер»",
            "amount": 2100000,
            "parts_confirmed": False,
            "budget_approved": False,
        },
        [plant],
        [urgent],
        due=date(2026, 12, 5),
        created_by=warehouse,
    )
    _comment(frame, warehouse, "Сумма выше порога, после деталей заказ пойдёт на согласование бюджета.")

    production = _card(
        columns[4],
        "ЗК-1020",
        "Крышка подшипника, серия",
        "Бюджет согласован, заказ запущен. Состав работы — в списке ниже.",
        {
            "customer": "ПАО «Балтика Маш»",
            "amount": 890000,
            "parts_confirmed": True,
            "budget_approved": True,
        },
        [worker],
        [series],
        due=date(2026, 12, 22),
        created_by=director,
    )
    checklist = Checklist.objects.create(card=production, title="Состав заказа", position=0)
    for index, text in enumerate(["Отливка крышек", "Механообработка", "Контроль ОТК"]):
        ChecklistItem.objects.create(
            checklist=checklist,
            text=text,
            done=index == 0,
            position=index,
        )
    _comment(production, director, "Бюджет согласован, серию запускаем.")

    closing = _card(
        columns[5],
        "ЗК-1011",
        "Опора узла",
        "Производство сдало заказ. Бухгалтерия отмечает, что закрывающие поступления прошли.",
        {
            "customer": "ООО «Опора»",
            "amount": 450000,
            "parts_confirmed": True,
            "budget_approved": True,
        },
        [accountant],
        [],
        created_by=worker,
    )
    _comment(closing, worker, "Узел собран, акт передан в бухгалтерию.")

    closed = _card(
        columns[6],
        "ЗК-1004",
        "Кронштейн крепления",
        "Поступления отмечены, заказ закрыт.",
        {
            "customer": "ООО «Крепёж»",
            "amount": 120000,
            "parts_confirmed": True,
            "budget_approved": True,
        },
        [accountant],
        [],
        created_by=accountant,
    )
    Activity.objects.create(
        card=closed,
        actor=accountant,
        kind=Activity.Kind.MOVED,
        payload={
            "from_column_id": columns[5].id,
            "from_column_name": columns[5].name,
            "to_column_id": columns[6].id,
            "to_column_name": columns[6].name,
        },
    )
    _comment(closed, accountant, "Оплата и накладная получены, заказ закрыт.")
    return board
