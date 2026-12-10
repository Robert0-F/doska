from datetime import date

from apps.accounts.models import Membership, Organization, Position, User
from apps.boards.models import Activity, Board, BoardMember, Card, Checklist, ChecklistItem, Column, Comment, Label
from apps.workflow.models import BoardField, Transition


DEMO_PASSWORD = "demo"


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


def _org(name: str):
    Organization.objects.filter(name=name).delete()
    return Organization.objects.create(name=name)


def _person(org, account, first, last, job, *, admin=False):
    position, _created = Position.objects.get_or_create(organization=org, name=job)
    username = f"{org.name}:{account}"
    User.objects.filter(username=username).delete()
    user = User.objects.create_user(
        username=username,
        password=DEMO_PASSWORD,
        first_name=first,
        last_name=last,
        display_name=f"{first} {last}",
        position=position,
        is_staff=admin,
        is_superuser=admin,
    )
    Membership.objects.create(user=user, organization=org, is_admin=admin, account=account)
    return user


def _board(org, title, background, people):
    board = Board.objects.create(organization=org, title=title, background=background)
    for person in people:
        BoardMember.objects.create(board=board, user=person)
    return board


def _columns(board, specs):
    return [
        Column.objects.create(board=board, name=name, color=color, position=index)
        for index, (name, color) in enumerate(specs)
    ]


def _link(board, columns, start, finish, people, *, comment=False, required=None, conditions=None, approvals=None):
    return Transition(
        board=board,
        from_column=columns[start],
        to_column=columns[finish],
        allowed_user_ids=[person.id for person in people],
        require_comment=comment,
        required_fields=required or [],
        conditions=conditions or [],
        approval_user_ids=[person.id for person in (approvals or [])],
    )


def _seed_metal():
    org = _org("Металл")
    admin = _person(org, "admin", "Иван", "Орлов", "Администратор", admin=True)
    klad = _person(org, "klad", "Пётр", "Белов", "Кладовщик")
    master = _person(org, "master", "Ольга", "Раина", "Мастер цеха")
    welder = _person(org, "welder", "Сергей", "Ким", "Сварщик")
    qc = _person(org, "qc", "Нина", "Волкова", "Контролёр ОТК")
    board = _board(org, "Заказы металла", "#0b6f9a", [admin, klad, master, welder, qc])
    columns = _columns(board, [
        ("Заявка", "#6b778c"),
        ("Проверка металла", "#579dff"),
        ("Раскрой", "#f5cd47"),
        ("Сварка", "#e2b203"),
        ("Покраска", "#4bce97"),
        ("ОТК", "#9f8fef"),
        ("Отгрузка", "#8c9bab"),
    ])
    BoardField.objects.bulk_create([
        BoardField(board=board, key="customer", label="Заказчик", field_type="text", position=0, show_on_card=True),
        BoardField(board=board, key="amount", label="Сумма", field_type="money", position=1, show_on_card=True),
        BoardField(
            board=board, key="metal_ok", label="Металл проверен", field_type="boolean", position=2,
            editor_user_ids=[klad.id], column_ids=[columns[1].id],
        ),
        BoardField(
            board=board, key="weld_ok", label="Шов принят", field_type="boolean", position=3,
            editor_user_ids=[welder.id], column_ids=[columns[3].id],
            unlock_conditions=[{"type": "flag", "field": "metal_ok"}],
        ),
    ])
    small = [{"type": "money_lte", "field": "amount", "value": 500000}]
    large = [{"type": "money_gt", "field": "amount", "value": 500000}]
    transitions = [
        _link(board, columns, 0, 1, [klad]),
        _link(board, columns, 1, 2, [klad], required=["metal_ok"]),
        _link(board, columns, 2, 3, [master], required=["metal_ok"], conditions=large),
        _link(board, columns, 2, 4, [master], required=["metal_ok"], conditions=small),
        _link(board, columns, 3, 4, [master, welder], approvals=[master, welder]),
        _link(board, columns, 4, 5, [welder]),
        _link(board, columns, 5, 6, [qc], comment=True),
    ]
    owners = [klad, klad, master, welder, welder, qc, qc]
    for index in range(1, len(columns)):
        transitions.append(_link(board, columns, index, index - 1, [owners[index]], comment=True))
    Transition.objects.bulk_create(transitions)

    urgent = Label.objects.create(board=board, name="Срочно", color="#c9372c")
    series = Label.objects.create(board=board, name="Серия", color="#0c66e4")
    _card(
        columns[0], "ЗК-1042", "Корпус редуктора, партия 40 шт",
        "Заявка с площадки. Кладовщик принимает металл и передаёт на проверку.",
        {"customer": "ООО «Северсталь»", "amount": 1280000},
        [klad], [urgent], due=date(2026, 12, 18), created_by=klad,
    )
    _card(
        columns[2], "ЗК-1060", "Болты М12, дозаказ",
        "Мелкий заказ: металл уже проверен, сумма ниже порога. Короткий путь в покраску открыт, в сварку — нет.",
        {"customer": "ООО «Крепёж»", "amount": 86000, "metal_ok": True},
        [klad], [], created_by=klad,
    )
    _card(
        columns[1], "ЗК-1048", "Вал приводной",
        "Металл на проверке. Пока кладовщик не подтвердит марку, в раскрой не уйдёт.",
        {"customer": "ООО «Мотор»", "amount": 640000},
        [klad], [], created_by=klad,
    )
    flanges = _card(
        columns[2], "ЗК-1055", "Комплект фланцев",
        "Сумма ниже порога. После проверки металла заказ идёт сразу в покраску, минуя сварку.",
        {"customer": "АО «Нева-Маш»", "amount": 310000, "metal_ok": False},
        [master], [], due=date(2026, 12, 15), created_by=klad,
    )
    _comment(flanges, klad, "Металл пришёл, жду отметку проверки перед раскроем.")
    frame = _card(
        columns[2], "ЗК-1033", "Рама конвейера",
        "Крупный заказ. После проверки металла его нельзя отправить сразу в покраску — только в сварку, и там нужны две подписи.",
        {"customer": "ООО «ЛенКонвейер»", "amount": 2100000, "metal_ok": False},
        [master], [urgent], due=date(2026, 12, 5), created_by=klad,
    )
    _comment(frame, klad, "Сумма выше порога, после проверки рама пойдёт на сварку.")
    paint = _card(
        columns[4], "ЗК-1020", "Крышка подшипника, серия",
        "Сварка и подписи пройдены, заказ в покраске.",
        {"customer": "ПАО «Балтика Маш»", "amount": 890000, "metal_ok": True, "weld_ok": True},
        [welder], [series], due=date(2026, 12, 22), created_by=master,
    )
    checklist = Checklist.objects.create(card=paint, title="Состав заказа", position=0)
    for index, text in enumerate(["Грунт", "Эмаль", "Сушка"]):
        ChecklistItem.objects.create(checklist=checklist, text=text, done=index == 0, position=index)
    _comment(paint, master, "Шов принят, отдаём в покраску.")
    closing = _card(
        columns[5], "ЗК-1011", "Опора узла",
        "Покраска сдана. Контролёр закрывает заказ комментарием и отправляет на отгрузку.",
        {"customer": "ООО «Опора»", "amount": 450000, "metal_ok": True, "weld_ok": True},
        [qc], [], created_by=welder,
    )
    _comment(closing, welder, "Узел покрашен, акт передан в ОТК.")
    shipped = _card(
        columns[6], "ЗК-1004", "Кронштейн крепления",
        "ОТК принял, заказ уехал заказчику.",
        {"customer": "ООО «Крепёж»", "amount": 120000, "metal_ok": True, "weld_ok": True},
        [qc], [], created_by=qc,
    )
    _comment(shipped, qc, "Геометрия в допуске, отгрузили.")
    return board


def _seed_wood():
    org = _org("Дерево")
    admin = _person(org, "admin", "Мария", "Лесная", "Администратор", admin=True)
    measure = _person(org, "measure", "Артём", "Соснов", "Замерщик")
    carpenter = _person(org, "carpenter", "Илья", "Дубов", "Столяр")
    painter = _person(org, "painter", "Елена", "Берёзова", "Маляр")
    board = _board(org, "Столярные заказы", "#1f7a4d", [admin, measure, carpenter, painter])
    columns = _columns(board, [
        ("Замер", "#6b778c"),
        ("Раскрой", "#c27c0e"),
        ("Сборка", "#579dff"),
        ("Шлифовка", "#f5cd47"),
        ("Покрытие", "#9f8fef"),
        ("Установка", "#4bce97"),
    ])
    BoardField.objects.bulk_create([
        BoardField(board=board, key="customer", label="Заказчик", field_type="text", position=0, show_on_card=True),
        BoardField(board=board, key="amount", label="Сумма", field_type="money", position=1, show_on_card=True),
        BoardField(
            board=board, key="measured", label="Замер сняли", field_type="boolean", position=2,
            editor_user_ids=[measure.id], column_ids=[columns[0].id],
        ),
        BoardField(
            board=board, key="sanded", label="Отшлифовано", field_type="boolean", position=3,
            editor_user_ids=[carpenter.id], column_ids=[columns[3].id],
            unlock_conditions=[{"type": "flag", "field": "measured"}],
        ),
    ])
    transitions = [
        _link(board, columns, 0, 1, [measure], required=["measured"]),
        _link(board, columns, 1, 2, [carpenter]),
        _link(board, columns, 2, 3, [carpenter]),
        _link(board, columns, 3, 4, [painter], required=["sanded"]),
        _link(board, columns, 4, 5, [measure], comment=True),
    ]
    owners = [measure, carpenter, carpenter, carpenter, painter, measure]
    for index in range(1, len(columns)):
        transitions.append(_link(board, columns, index, index - 1, [owners[index]], comment=True))
    Transition.objects.bulk_create(transitions)
    oak = Label.objects.create(board=board, name="Дуб", color="#8b5a2b")
    rush = Label.objects.create(board=board, name="Срок горит", color="#c9372c")
    _card(
        columns[0], "ДР-210", "Кухня на Кирочную",
        "Нужен выезд на замер. Пока замер не отмечен, в раскрой карточку не пустят.",
        {"customer": "Семья Ковалёвых", "amount": 640000},
        [measure], [rush], due=date(2026, 12, 20), created_by=measure,
    )
    _card(
        columns[2], "ДР-188", "Дверь из ясеня",
        "Раскрой готов, столяр собирает полотно.",
        {"customer": "Кафе «Берёзка»", "amount": 92000, "measured": True},
        [carpenter], [oak], created_by=measure,
    )
    _card(
        columns[3], "ДР-174", "Лестница на второй свет",
        "Сборка сдана. Шлифовку отмечает столяр, и только после этого маляр открывает покрытие.",
        {"customer": "Дом на Крестовском", "amount": 780000, "measured": True, "sanded": False},
        [carpenter], [oak], due=date(2026, 12, 28), created_by=carpenter,
    )
    _card(
        columns[4], "ДР-161", "Подоконники, три окна",
        "Шлифовка готова, Елена кладёт масло.",
        {"customer": "ООО «Паркет-Сервис»", "amount": 54000, "measured": True, "sanded": True},
        [painter], [], created_by=carpenter,
    )
    installed = _card(
        columns[5], "ДР-140", "Стеллаж в кабинет",
        "Покрытие высохло, замерщик ставит стеллаж у заказчика.",
        {"customer": "ИП Новиков", "amount": 38000, "measured": True, "sanded": True},
        [measure], [], created_by=painter,
    )
    _comment(installed, painter, "Масло высохло, можно везти на установку.")
    return board


def seed_demo() -> Board:
    Organization.objects.filter(name="Завод").delete()
    User.objects.filter(username__in=[
        "admin", "warehouse", "plant_director", "director", "accountant", "worker",
    ]).delete()
    metal = _seed_metal()
    _seed_wood()
    return metal
