from datetime import datetime

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Membership, Organization, Position, User
from apps.boards.models import Activity, AuditEvent, Board, BoardMember, Card, Checklist, ChecklistItem, Column, Comment, Label
from apps.workflow.models import Approval, BoardField, Transition

DEMO_PASSWORD = "demo"


def at(month, day, hour=10, minute=0):
    return timezone.make_aware(datetime(2026, month, day, hour, minute))


def _touch(obj, **fields):
    obj.__class__.objects.filter(pk=obj.pk).update(**fields)


def wipe_database():
    AuditEvent.objects.all().delete()
    Organization.objects.all().delete()
    User.objects.all().delete()


def _note(org, actor, when, action, message, *, object_type="", object_id=""):
    event = AuditEvent.objects.create(
        organization=org,
        actor=actor,
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        message=message[:300],
        payload={},
    )
    _touch(event, created_at=when)
    return event


def _person(org, account, first, last, job, *, admin=False):
    position, _created = Position.objects.get_or_create(organization=org, name=job)
    user = User.objects.create_user(
        username=f"{org.name}:{account}",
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


def _hire(org, specs, when):
    people = {}
    for account, first, last, job, admin in specs:
        person = _person(org, account, first, last, job, admin=admin)
        people[account] = person
        if admin:
            _note(org, person, when, "organization_registered", f"Зарегистрирована организация «{org.name}», администратор {person.display_name}")
        else:
            _note(
                org,
                people["admin"],
                when,
                "colleague_created",
                f"Создан сотрудник {person.display_name}, должность «{job}»",
                object_type="user",
                object_id=person.id,
            )
        _note(org, person, when, "login", f"Вход: {person.display_name}", object_type="user", object_id=person.id)
    return people


def _board(org, title, background, people, when, actor):
    board = Board.objects.create(organization=org, title=title, background=background)
    for person in people:
        BoardMember.objects.create(board=board, user=person)
        if person.id != actor.id:
            _note(org, actor, when, "member_added", f"{person.display_name} добавлен на доску «{title}»", object_type="board", object_id=board.id)
    _note(org, actor, when, "board_created", f"Создана доска «{title}»", object_type="board", object_id=board.id)
    return board


def _columns(board, names):
    palette = ["#6b778c", "#579dff", "#f5cd47", "#e2b203", "#4bce97", "#9f8fef", "#8c9bab", "#c27c0e"]
    return {
        name: Column.objects.create(board=board, name=name, color=palette[index % len(palette)], position=index)
        for index, name in enumerate(names)
    }


def _chain(board, columns, names, forwards, backs):
    links = []
    for index in range(len(names) - 1):
        links.append(Transition(
            board=board,
            from_column=columns[names[index]],
            to_column=columns[names[index + 1]],
            allowed_user_ids=[person.id for person in forwards[index]],
            require_comment=False,
            required_fields=[],
            conditions=[],
            approval_user_ids=[],
            allowed_roles=[],
            approval_roles=[],
        ))
        links.append(Transition(
            board=board,
            from_column=columns[names[index + 1]],
            to_column=columns[names[index]],
            allowed_user_ids=[person.id for person in backs[index]],
            require_comment=True,
            required_fields=[],
            conditions=[],
            approval_user_ids=[],
            allowed_roles=[],
            approval_roles=[],
        ))
    Transition.objects.bulk_create(links)


def _enable_archive(board, senders, viewers):
    board.archive_enabled = True
    board.archive_user_ids = [person.id for person in senders]
    board.archive_viewer_ids = [person.id for person in viewers]
    board.save(update_fields=["archive_enabled", "archive_user_ids", "archive_viewer_ids"])


def _tell(org, board, people, columns, labels, spec):
    path = spec["path"]
    column_name, author_key, born = path[0]
    author = people[author_key]
    values = {"customer": spec["customer"], "amount": spec["amount"]}
    values.update(spec.get("flags", {}))
    final_name, _final_who, final_when = path[-1]
    card = Card.objects.create(
        column=columns[final_name],
        code=spec["code"],
        title=spec["title"],
        description=spec["description"],
        position=spec.get("position", 0),
        due_date=spec.get("due"),
        field_values=values,
        created_by=author,
    )
    card.assignees.set([people[key] for key in spec.get("assignees", [author_key])])
    if spec.get("labels"):
        card.labels.set([labels[key] for key in spec["labels"]])
    _touch(card, created_at=born, updated_at=final_when)
    created = Activity.objects.create(card=card, actor=author, kind=Activity.Kind.CREATED, payload={})
    _touch(created, created_at=born)
    _note(
        org, author, born, "card_created",
        f"Создан заказ {card.code} «{card.title}»",
        object_type="card", object_id=card.id,
    )
    previous = column_name
    for next_name, who, when in path[1:]:
        actor = people[who]
        moved = Activity.objects.create(
            card=card,
            actor=actor,
            kind=Activity.Kind.MOVED,
            payload={"from_column_name": previous, "to_column_name": next_name},
        )
        _touch(moved, created_at=when)
        _note(
            org, actor, when, "card_moved",
            f"{card.code} переведён из «{previous}» в «{next_name}»",
            object_type="card", object_id=card.id,
        )
        previous = next_name
    for who, when, body in spec.get("comments", []):
        actor = people[who]
        comment = Comment.objects.create(card=card, author=actor, body=body)
        _touch(comment, created_at=when)
        mark = Activity.objects.create(card=card, actor=actor, kind=Activity.Kind.COMMENTED, payload={})
        _touch(mark, created_at=when)
    for who, when in spec.get("signed", []):
        actor = people[who]
        approval = Approval.objects.create(card=card, user=actor, role="")
        _touch(approval, created_at=when)
        mark = Activity.objects.create(
            card=card, actor=actor, kind=Activity.Kind.APPROVED,
            payload={"user_id": actor.id, "name": actor.display_name},
        )
        _touch(mark, created_at=when)
    for title, items in spec.get("lists", []):
        checklist = Checklist.objects.create(card=card, title=title, position=0)
        for index, (text, done) in enumerate(items):
            ChecklistItem.objects.create(checklist=checklist, text=text, done=done, position=index)
    archive = spec.get("archive")
    if archive:
        who, when = archive
        actor = people[who]
        _touch(
            card,
            archived_at=when,
            archived_by=actor,
            archived_column_name=final_name,
            updated_at=when,
        )
        mark = Activity.objects.create(
            card=card, actor=actor, kind=Activity.Kind.ARCHIVED, payload={"column_name": final_name},
        )
        _touch(mark, created_at=when)
        _note(
            org, actor, when, "card_archived",
            f"{card.code} отправлен в архив из «{final_name}»",
            object_type="card", object_id=card.id,
        )
    return card


def _logins(org, people, visits):
    for account, when in visits:
        person = people[account]
        _note(org, person, when, "login", f"Вход: {person.display_name}", object_type="user", object_id=person.id)


def _failed(org, account, when):
    _note(org, None, when, "login_failed", f"Неудачный вход: {account}")


def _seed_metal():
    org = Organization.objects.create(name="Металл")
    people = _hire(org, [
        ("admin", "Иван", "Орлов", "Администратор", True),
        ("klad", "Пётр", "Белов", "Кладовщик", False),
        ("master", "Ольга", "Раина", "Мастер цеха", False),
        ("welder", "Сергей", "Ким", "Сварщик", False),
        ("qc", "Нина", "Волкова", "Контролёр ОТК", False),
        ("cutter", "Илья", "Морозов", "Резчик", False),
        ("painter", "Егор", "Сажин", "Маляр", False),
        ("supply", "Анна", "Репина", "Снабженец", False),
        ("engineer", "Павел", "Громов", "Инженер", False),
        ("turner", "Денис", "Югов", "Токарь", False),
        ("miller", "Кирилл", "Лапин", "Фрезеровщик", False),
        ("clerk", "Марина", "Соболь", "Учётчик", False),
        ("driver", "Олег", "Шаров", "Водитель", False),
        ("shift", "Алина", "Корж", "Начальник смены", False),
        ("welder2", "Роман", "Ивлев", "Сварщик", False),
        ("qc2", "Татьяна", "Белых", "Контролёр ОТК", False),
        ("store", "Виктор", "Пак", "Кладовщик", False),
        ("buyer", "Светлана", "Новак", "Закупщик", False),
        ("planner", "Глеб", "Осин", "Плановик", False),
        ("apprentice", "Никита", "Русов", "Ученик", False),
    ], at(6, 10, 9, 5))
    opened = at(6, 16, 11, 0)
    shop = [
        people[key] for key in (
            "admin", "klad", "master", "welder", "welder2", "qc", "qc2", "cutter",
            "painter", "engineer", "turner", "shift", "driver", "planner", "apprentice", "clerk",
        )
    ]
    board = _board(org, "Заказы металла", "#0b6f9a", shop, opened, people["admin"])
    names = ["Заявка", "Проверка металла", "Раскрой", "Сварка", "Покраска", "ОТК", "Отгрузка"]
    columns = _columns(board, names)
    BoardField.objects.bulk_create([
        BoardField(board=board, key="customer", label="Заказчик", field_type="text", position=0, show_on_card=True),
        BoardField(board=board, key="amount", label="Сумма", field_type="money", position=1, show_on_card=True),
        BoardField(
            board=board, key="metal_ok", label="Металл проверен", field_type="boolean", position=2,
            editor_user_ids=[people["klad"].id, people["store"].id], column_ids=[columns["Проверка металла"].id],
        ),
        BoardField(
            board=board, key="weld_ok", label="Шов принят", field_type="boolean", position=3,
            editor_user_ids=[people["welder"].id, people["welder2"].id], column_ids=[columns["Сварка"].id],
            unlock_conditions=[{"type": "flag", "field": "metal_ok"}],
        ),
    ])
    small = [{"type": "money_lte", "field": "amount", "value": 500000}]
    large = [{"type": "money_gt", "field": "amount", "value": 500000}]
    Transition.objects.bulk_create([
        Transition(board=board, from_column=columns["Заявка"], to_column=columns["Проверка металла"], allowed_user_ids=[people["klad"].id, people["clerk"].id], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Проверка металла"], to_column=columns["Раскрой"], allowed_user_ids=[people["klad"].id], required_fields=["metal_ok"], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Раскрой"], to_column=columns["Сварка"], allowed_user_ids=[people["master"].id, people["shift"].id], required_fields=["metal_ok"], conditions=large, allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Раскрой"], to_column=columns["Покраска"], allowed_user_ids=[people["master"].id], required_fields=["metal_ok"], conditions=small, allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Сварка"], to_column=columns["Покраска"], allowed_user_ids=[people["welder"].id, people["welder2"].id], approval_user_ids=[people["master"].id, people["welder"].id], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Покраска"], to_column=columns["ОТК"], allowed_user_ids=[people["painter"].id], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["ОТК"], to_column=columns["Отгрузка"], allowed_user_ids=[people["qc"].id, people["qc2"].id], require_comment=True, allowed_roles=[], approval_roles=[]),
    ])
    _chain_back(board, columns, names, [people["klad"], people["klad"], people["master"], people["welder"], people["painter"], people["qc"]])
    _enable_archive(board, [people["qc"], people["qc2"], people["driver"]], [people["admin"], people["master"], people["shift"], people["planner"]])
    _note(org, people["admin"], opened, "workflow_saved", "Сохранены правила доски «Заказы металла»", object_type="board", object_id=board.id)
    labels = {
        "urgent": Label.objects.create(board=board, name="Срочно", color="#c9372c"),
        "series": Label.objects.create(board=board, name="Серия", color="#0c66e4"),
    }
    common = dict(org=org, board=board, people=people, columns=columns, labels=labels)
    shipped = [
        ("ЗК-1802", "Кронштейн крепления, партия 20", "ООО «Крепёж»", 120000, at(6, 18, 16, 40), "Первая отгрузка после запуска доски. Геометрия в допуске."),
        ("ЗК-1866", "Фланец Ду80, 12 штук", "АО «Нева-Маш»", 310000, at(7, 9, 15, 10), "Мелкий заказ прошёл мимо сварки, сразу из раскроя в покраску."),
        ("ЗК-1940", "Рама рольганга", "ООО «ЛенКонвейер»", 1750000, at(8, 21, 17, 5), "Крупный заказ: две подписи на сварке, потом ОТК и машина."),
        ("ЗК-2033", "Кожух вентилятора", "ПАО «Балтика Маш»", 240000, at(9, 14, 12, 30), "Серия. Шов ровный, краска без потёков."),
        ("ЗК-2144", "Опора конвейера", "ООО «Опора»", 450000, at(10, 2, 18, 0), "Сдали до срока. Заказчик забрал сам."),
        ("ЗК-2190", "Направляющая, 8 метров", "ООО «Северсталь»", 190000, at(11, 19, 16, 15), "Ноябрьская отгрузка. Водитель увёз в ту же смену."),
    ]
    for code, title, customer, amount, done, comment in shipped:
        born = at(done.month, max(1, done.day - 12), 9, 20)
        _tell(**common, spec={
            "code": code, "title": title, "description": comment,
            "customer": customer, "amount": amount,
            "flags": {"metal_ok": True, "weld_ok": amount > 500000},
            "assignees": ["qc"],
            "path": [
                ("Заявка", "klad", born),
                ("Проверка металла", "klad", at(born.month, born.day + 1, 11, 0)),
                ("Раскрой", "cutter", at(born.month, min(28, born.day + 3), 14, 10)),
                ("Покраска", "painter", at(done.month, max(1, done.day - 4), 10, 30)),
                ("ОТК", "qc", at(done.month, max(1, done.day - 1), 15, 0)),
                ("Отгрузка", "driver", done),
            ],
            "comments": [("qc", done, comment)],
            "archive": ("qc", done),
        })
    live = [
        {
            "code": "ЗК-2408", "title": "Корпус редуктора, партия 40 шт",
            "description": "Новая заявка с площадки. Сертификат на лист ещё не приложен.",
            "customer": "ООО «Северсталь»", "amount": 1280000, "labels": ["urgent"],
            "assignees": ["klad"], "due": datetime(2026, 12, 18).date(),
            "path": [("Заявка", "klad", at(12, 8, 9, 40))],
            "comments": [("klad", at(12, 8, 9, 50), "Жду сертификат на лист 10 мм, без него на проверку не возьму.")],
        },
        {
            "code": "ЗК-2391", "title": "Вал приводной",
            "description": "Металл на проверке. Марку ещё не подтвердили.",
            "customer": "ООО «Мотор»", "amount": 640000, "assignees": ["klad"],
            "due": datetime(2026, 12, 22).date(),
            "path": [
                ("Заявка", "planner", at(12, 2, 10, 0)),
                ("Проверка металла", "klad", at(12, 4, 11, 20)),
            ],
            "comments": [("klad", at(12, 4, 11, 30), "Лист на месте, сверяю плавку с накладной.")],
        },
        {
            "code": "ЗК-2374", "title": "Болты М12, дозаказ",
            "description": "Сумма ниже порога. После раскроя можно сразу в покраску.",
            "customer": "ООО «Крепёж»", "amount": 86000, "flags": {"metal_ok": True},
            "assignees": ["cutter"],
            "path": [
                ("Заявка", "clerk", at(11, 26, 9, 10)),
                ("Проверка металла", "klad", at(11, 27, 12, 0)),
                ("Раскрой", "cutter", at(12, 1, 15, 40)),
            ],
            "comments": [("cutter", at(12, 1, 15, 45), "Прут на станке, к вечеру отдам пачку в покраску.")],
        },
        {
            "code": "ЗК-2360", "title": "Рама конвейера",
            "description": "Сумма выше порога: из раскроя только в сварку, и там две подписи.",
            "customer": "ООО «ЛенКонвейер»", "amount": 2100000, "flags": {"metal_ok": True},
            "labels": ["urgent"], "assignees": ["master"], "due": datetime(2026, 12, 16).date(),
            "path": [
                ("Заявка", "planner", at(11, 20, 10, 0)),
                ("Проверка металла", "klad", at(11, 22, 13, 0)),
                ("Раскрой", "cutter", at(11, 28, 16, 20)),
            ],
            "comments": [("master", at(11, 28, 17, 0), "Карту раскроя проверила. Завтра ставлю Сергея и Романа на раму.")],
        },
        {
            "code": "ЗК-2312", "title": "Бак гидросистемы",
            "description": "Шов варят. Подпись мастера уже есть, сварщик ещё не закрыл.",
            "customer": "АО «Нева-Маш»", "amount": 980000,
            "flags": {"metal_ok": True, "weld_ok": False},
            "assignees": ["welder", "welder2"], "due": datetime(2026, 12, 14).date(),
            "path": [
                ("Заявка", "klad", at(11, 8, 9, 30)),
                ("Проверка металла", "klad", at(11, 9, 11, 0)),
                ("Раскрой", "cutter", at(11, 12, 14, 0)),
                ("Сварка", "welder", at(11, 18, 10, 15)),
            ],
            "signed": [("master", at(12, 3, 16, 40))],
            "comments": [("welder2", at(12, 9, 8, 50), "Корень шва прошёл, осталась облицовка крышки.")],
        },
        {
            "code": "ЗК-2288", "title": "Крышка подшипника, серия",
            "description": "Сварка закрыта, Егор кладёт эмаль.",
            "customer": "ПАО «Балтика Маш»", "amount": 890000,
            "flags": {"metal_ok": True, "weld_ok": True},
            "labels": ["series"], "assignees": ["painter"], "due": datetime(2026, 12, 20).date(),
            "path": [
                ("Заявка", "planner", at(10, 20, 10, 0)),
                ("Проверка металла", "klad", at(10, 21, 12, 0)),
                ("Раскрой", "turner", at(10, 24, 15, 0)),
                ("Сварка", "welder", at(10, 28, 11, 0)),
                ("Покраска", "painter", at(11, 6, 9, 40)),
            ],
            "signed": [("master", at(11, 2, 13, 0)), ("welder", at(11, 4, 17, 10))],
            "lists": [("Состав заказа", [("Грунт", True), ("Эмаль", False), ("Сушка", False)])],
            "comments": [("painter", at(12, 7, 14, 20), "Грунт высох. Эмаль кладу завтра с утра, партия сырая на ощупь.")],
        },
        {
            "code": "ЗК-2240", "title": "Опора узла",
            "description": "Покраска сдана. Нина сверяет чертёж перед отгрузкой.",
            "customer": "ООО «Опора»", "amount": 450000,
            "flags": {"metal_ok": True, "weld_ok": True}, "assignees": ["qc"],
            "path": [
                ("Заявка", "clerk", at(10, 6, 9, 0)),
                ("Проверка металла", "klad", at(10, 7, 11, 30)),
                ("Раскрой", "miller", at(10, 10, 16, 0)),
                ("Покраска", "painter", at(10, 18, 12, 0)),
                ("ОТК", "qc", at(11, 2, 10, 10)),
            ],
            "comments": [("painter", at(11, 1, 17, 40), "Узел покрашен, акт на столе у ОТК.")],
        },
        {
            "code": "ЗК-2215", "title": "Кронштейн крепления, довоз",
            "description": "ОТК уже пустил в отгрузку. Водитель забирает завтра.",
            "customer": "ООО «Крепёж»", "amount": 74000,
            "flags": {"metal_ok": True}, "assignees": ["driver"],
            "path": [
                ("Заявка", "buyer", at(11, 24, 10, 0)),
                ("Проверка металла", "klad", at(11, 25, 12, 10)),
                ("Раскрой", "cutter", at(11, 27, 15, 0)),
                ("Покраска", "painter", at(12, 2, 11, 0)),
                ("ОТК", "qc2", at(12, 5, 16, 30)),
                ("Отгрузка", "driver", at(12, 8, 9, 15)),
            ],
            "comments": [("qc2", at(12, 5, 16, 40), "Размеры в допуске. Можно грузить, машину просила на девятое.")],
        },
    ]
    for spec in live:
        _tell(**common, spec=spec)

    tool_people = [people[key] for key in ("admin", "engineer", "turner", "miller", "shift", "apprentice")]
    tools = _board(org, "Оснастка и ремонт", "#084e6e", tool_people, at(6, 20, 12, 0), people["admin"])
    tool_names = ["Заявка", "Диагностика", "Ремонт", "Проверка", "В строй"]
    tool_columns = _columns(tools, tool_names)
    BoardField.objects.bulk_create([
        BoardField(board=tools, key="customer", label="Участок", field_type="text", position=0, show_on_card=True),
        BoardField(board=tools, key="amount", label="Смета", field_type="money", position=1, show_on_card=True),
    ])
    _chain(
        tools, tool_columns, tool_names,
        [[people["shift"]], [people["engineer"]], [people["turner"], people["miller"]], [people["engineer"]]],
        [[people["engineer"]], [people["turner"]], [people["shift"]], [people["engineer"]]],
    )
    _enable_archive(tools, [people["engineer"], people["shift"]], [people["admin"], people["engineer"]])
    _note(org, people["admin"], at(6, 20, 12, 10), "workflow_saved", "Сохранены правила доски «Оснастка и ремонт»", object_type="board", object_id=tools.id)
    tool_labels = {"urgent": Label.objects.create(board=tools, name="Простой станка", color="#c9372c")}
    tool_common = dict(org=org, board=tools, people=people, columns=tool_columns, labels=tool_labels)
    _tell(**tool_common, spec={
        "code": "ОС-014", "title": "Кондуктор для фланцев",
        "description": "Вернули в работу в июле, стоит на участке сварки.",
        "customer": "Участок сварки", "amount": 0,
        "assignees": ["engineer"],
        "path": [
            ("Заявка", "shift", at(7, 2, 8, 30)),
            ("Диагностика", "engineer", at(7, 3, 11, 0)),
            ("Ремонт", "miller", at(7, 6, 14, 0)),
            ("Проверка", "engineer", at(7, 8, 16, 0)),
            ("В строй", "shift", at(7, 9, 9, 20)),
        ],
        "comments": [("engineer", at(7, 9, 9, 30), "База не гуляет, можно отдавать сварщикам.")],
        "archive": ("engineer", at(7, 9, 9, 40)),
    })
    _tell(**tool_common, spec={
        "code": "ОС-031", "title": "Матрица вырубки кожуха",
        "description": "После заточки снова в прессе.",
        "customer": "Участок раскроя", "amount": 46000,
        "assignees": ["turner"],
        "path": [
            ("Заявка", "cutter", at(10, 3, 10, 0)),
            ("Диагностика", "engineer", at(10, 4, 12, 0)),
            ("Ремонт", "turner", at(10, 8, 15, 0)),
            ("Проверка", "engineer", at(10, 12, 11, 0)),
            ("В строй", "shift", at(10, 13, 8, 50)),
        ],
        "archive": ("shift", at(10, 13, 9, 10)),
    })
    _tell(**tool_common, spec={
        "code": "ОС-044", "title": "Штамп крышки подшипника",
        "description": "Пуансон сколот. Денис точит новый.",
        "customer": "Пресс 2", "amount": 78000, "labels": ["urgent"],
        "assignees": ["turner", "apprentice"], "due": datetime(2026, 12, 13).date(),
        "path": [
            ("Заявка", "shift", at(12, 6, 7, 40)),
            ("Диагностика", "engineer", at(12, 6, 11, 15)),
            ("Ремонт", "turner", at(12, 7, 9, 0)),
        ],
        "comments": [("turner", at(12, 9, 16, 5), "Никита держит заготовку, к утру сниму размер.")],
    })
    _tell(**tool_common, spec={
        "code": "ОС-046", "title": "Кондуктор направляющей",
        "description": "Павел смотрит, почему отверстие ушло на миллиметр.",
        "customer": "Участок сборки", "amount": 0, "assignees": ["engineer"],
        "path": [
            ("Заявка", "master", at(12, 9, 13, 20)),
            ("Диагностика", "engineer", at(12, 9, 15, 0)),
        ],
    })
    _logins(org, people, [
        ("master", at(7, 15, 8, 5)), ("welder", at(8, 3, 7, 50)), ("qc", at(9, 1, 8, 10)),
        ("planner", at(9, 18, 9, 0)), ("painter", at(10, 7, 8, 20)), ("shift", at(11, 4, 7, 40)),
        ("admin", at(11, 20, 18, 10)), ("driver", at(12, 8, 8, 0)), ("klad", at(12, 10, 8, 12)),
    ])
    _failed(org, "klad", at(8, 19, 8, 2))
    return board


def _chain_back(board, columns, names, owners):
    Transition.objects.bulk_create([
        Transition(
            board=board,
            from_column=columns[names[index + 1]],
            to_column=columns[names[index]],
            allowed_user_ids=[person.id for person in ([owners[index]] if not isinstance(owners[index], list) else owners[index])],
            require_comment=True,
            allowed_roles=[],
            approval_roles=[],
        )
        for index in range(len(names) - 1)
    ])


def _seed_wood():
    org = Organization.objects.create(name="Дерево")
    people = _hire(org, [
        ("admin", "Мария", "Лесная", "Администратор", True),
        ("measure", "Артём", "Соснов", "Замерщик", False),
        ("carpenter", "Илья", "Дубов", "Столяр", False),
        ("painter", "Елена", "Берёзова", "Маляр", False),
        ("cutter", "Борис", "Клён", "Распиловщик", False),
        ("assembler", "Катя", "Липа", "Сборщик", False),
        ("finisher", "Павел", "Орехов", "Отделочник", False),
        ("installer", "Дарья", "Кедр", "Монтажник", False),
        ("designer", "Софья", "Вяз", "Дизайнер", False),
        ("supply", "Максим", "Дуб", "Снабженец", False),
        ("books", "Юлия", "Ольха", "Бухгалтер", False),
        ("master", "Никита", "Ясень", "Мастер цеха", False),
        ("helper", "Глеб", "Сосна", "Подсобный", False),
        ("qc", "Вера", "Ель", "Приёмщик", False),
    ], at(6, 11, 10, 0))
    crew = [people[key] for key in ("admin", "measure", "carpenter", "painter", "cutter", "assembler", "finisher", "installer", "master", "helper", "qc")]
    board = _board(org, "Столярные заказы", "#1f7a4d", crew, at(6, 18, 11, 0), people["admin"])
    names = ["Замер", "Раскрой", "Сборка", "Шлифовка", "Покрытие", "Установка"]
    columns = _columns(board, names)
    BoardField.objects.bulk_create([
        BoardField(board=board, key="customer", label="Заказчик", field_type="text", position=0, show_on_card=True),
        BoardField(board=board, key="amount", label="Сумма", field_type="money", position=1, show_on_card=True),
        BoardField(board=board, key="measured", label="Замер сняли", field_type="boolean", position=2, editor_user_ids=[people["measure"].id], column_ids=[columns["Замер"].id]),
        BoardField(board=board, key="sanded", label="Отшлифовано", field_type="boolean", position=3, editor_user_ids=[people["carpenter"].id, people["finisher"].id], column_ids=[columns["Шлифовка"].id], unlock_conditions=[{"type": "flag", "field": "measured"}]),
    ])
    Transition.objects.bulk_create([
        Transition(board=board, from_column=columns["Замер"], to_column=columns["Раскрой"], allowed_user_ids=[people["measure"].id], required_fields=["measured"], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Раскрой"], to_column=columns["Сборка"], allowed_user_ids=[people["carpenter"].id, people["assembler"].id], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Сборка"], to_column=columns["Шлифовка"], allowed_user_ids=[people["carpenter"].id], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Шлифовка"], to_column=columns["Покрытие"], allowed_user_ids=[people["painter"].id, people["finisher"].id], required_fields=["sanded"], allowed_roles=[], approval_roles=[]),
        Transition(board=board, from_column=columns["Покрытие"], to_column=columns["Установка"], allowed_user_ids=[people["installer"].id, people["measure"].id], require_comment=True, allowed_roles=[], approval_roles=[]),
    ])
    _chain_back(board, columns, names, [people["measure"], people["cutter"], people["carpenter"], people["finisher"], people["painter"]])
    _enable_archive(board, [people["installer"], people["measure"]], [people["admin"], people["master"], people["books"]])
    _note(org, people["admin"], at(6, 18, 11, 20), "workflow_saved", "Сохранены правила доски «Столярные заказы»", object_type="board", object_id=board.id)
    labels = {
        "oak": Label.objects.create(board=board, name="Дуб", color="#8b5a2b"),
        "rush": Label.objects.create(board=board, name="Срок горит", color="#c9372c"),
    }
    common = dict(org=org, board=board, people=people, columns=columns, labels=labels)
    done = [
        ("ДР-190", "Шкаф в прихожую", "Семья Ковалёвых", 86000, at(6, 28, 17, 0), "Поставили до дождя, заказчик принял без замечаний."),
        ("ДР-214", "Стол из дуба", "Кафе «Берёзка»", 124000, at(7, 22, 16, 30), "Масло в два слоя, на месте собрали."),
        ("ДР-240", "Кухня на Васильевском", "ИП Новиков", 540000, at(8, 19, 18, 10), "Монтаж занял два дня, фасады сели ровно."),
        ("ДР-266", "Беседка во дворе", "Дом на Крестовском", 310000, at(9, 25, 15, 40), "Сдали до холодов."),
        ("ДР-288", "Подоконники в офис", "ООО «Паркет-Сервис»", 72000, at(11, 12, 13, 20), "Три окна, цвет совпал с образцом."),
    ]
    for code, title, customer, amount, closed, comment in done:
        _tell(**common, spec={
            "code": code, "title": title, "description": comment,
            "customer": customer, "amount": amount, "flags": {"measured": True, "sanded": True},
            "assignees": ["installer"], "labels": ["oak"] if "дуб" in title.lower() else [],
            "path": [
                ("Замер", "measure", at(closed.month, max(1, closed.day - 20), 10, 0)),
                ("Раскрой", "cutter", at(closed.month, max(1, closed.day - 14), 12, 0)),
                ("Сборка", "carpenter", at(closed.month, max(1, closed.day - 9), 11, 0)),
                ("Шлифовка", "finisher", at(closed.month, max(1, closed.day - 5), 15, 0)),
                ("Покрытие", "painter", at(closed.month, max(1, closed.day - 2), 10, 30)),
                ("Установка", "installer", closed),
            ],
            "comments": [("installer", closed, comment)],
            "archive": ("installer", closed),
        })
    for spec in (
        {
            "code": "ДР-310", "title": "Кухня на Кирочную",
            "description": "Выезд назначен. Пока замер не отмечен, в раскрой карточку не пустят.",
            "customer": "Семья Орловых", "amount": 690000, "labels": ["rush"], "assignees": ["measure"],
            "due": datetime(2026, 12, 19).date(),
            "path": [("Замер", "designer", at(12, 7, 12, 10))],
            "comments": [("measure", at(12, 9, 18, 5), "Ключи обещали в четверг после шести.")],
        },
        {
            "code": "ДР-304", "title": "Дверь из ясеня",
            "description": "Полотно собрано, Илья ставит филёнки.",
            "customer": "Кафе «Берёзка»", "amount": 98000, "flags": {"measured": True},
            "labels": ["oak"], "assignees": ["carpenter"],
            "path": [
                ("Замер", "measure", at(11, 18, 11, 0)),
                ("Раскрой", "cutter", at(11, 21, 14, 0)),
                ("Сборка", "carpenter", at(11, 28, 10, 20)),
            ],
            "comments": [("carpenter", at(12, 8, 16, 0), "Петли подошли, осталась верхняя обвязка.")],
        },
        {
            "code": "ДР-296", "title": "Лестница на второй свет",
            "description": "Ступени стоят. Шлифовку ещё не закрыли, покрытие поэтому закрыто.",
            "customer": "Дом на Крестовском", "amount": 860000, "flags": {"measured": True, "sanded": False},
            "labels": ["oak", "rush"], "assignees": ["finisher", "helper"], "due": datetime(2026, 12, 24).date(),
            "path": [
                ("Замер", "measure", at(10, 15, 10, 0)),
                ("Раскрой", "cutter", at(10, 22, 13, 0)),
                ("Сборка", "carpenter", at(11, 5, 11, 0)),
                ("Шлифовка", "finisher", at(11, 20, 9, 30)),
            ],
            "comments": [("finisher", at(12, 6, 15, 10), "Тетивы готовы, ступени Глеб добьёт завтра.")],
        },
        {
            "code": "ДР-280", "title": "Подоконники, три окна",
            "description": "Шлифовка сдана, Елена кладёт масло.",
            "customer": "ООО «Паркет-Сервис»", "amount": 54000, "flags": {"measured": True, "sanded": True},
            "assignees": ["painter"],
            "path": [
                ("Замер", "measure", at(11, 2, 10, 0)),
                ("Раскрой", "cutter", at(11, 6, 12, 0)),
                ("Сборка", "assembler", at(11, 10, 14, 0)),
                ("Шлифовка", "finisher", at(11, 14, 11, 0)),
                ("Покрытие", "painter", at(11, 24, 10, 0)),
            ],
            "lists": [("Слои", [("Грунт", True), ("Масло", False)])],
        },
        {
            "code": "ДР-271", "title": "Стеллаж в кабинет",
            "description": "Покрытие высохло. Дарья ставит в субботу.",
            "customer": "ИП Новиков", "amount": 41000, "flags": {"measured": True, "sanded": True},
            "assignees": ["installer"],
            "path": [
                ("Замер", "measure", at(10, 28, 11, 0)),
                ("Раскрой", "cutter", at(11, 2, 13, 0)),
                ("Сборка", "assembler", at(11, 8, 15, 0)),
                ("Шлифовка", "carpenter", at(11, 12, 10, 0)),
                ("Покрытие", "painter", at(11, 18, 12, 0)),
                ("Установка", "installer", at(12, 4, 9, 40)),
            ],
            "comments": [("painter", at(11, 20, 17, 0), "Масло высохло, можно везти.")],
        },
    ):
        _tell(**common, spec=spec)

    kitchen_people = [people[key] for key in ("admin", "designer", "measure", "carpenter", "assembler", "installer", "supply", "books")]
    kitchen = _board(org, "Кухни и шкафы", "#145c32", kitchen_people, at(7, 1, 10, 0), people["admin"])
    kitchen_names = ["Замер", "Проект", "Цех", "Сборка", "Монтаж"]
    kitchen_columns = _columns(kitchen, kitchen_names)
    BoardField.objects.bulk_create([
        BoardField(board=kitchen, key="customer", label="Заказчик", field_type="text", position=0, show_on_card=True),
        BoardField(board=kitchen, key="amount", label="Смета", field_type="money", position=1, show_on_card=True),
    ])
    _chain(
        kitchen, kitchen_columns, kitchen_names,
        [[people["measure"]], [people["designer"]], [people["carpenter"]], [people["installer"]]],
        [[people["designer"]], [people["measure"]], [people["carpenter"]], [people["assembler"]]],
    )
    _enable_archive(kitchen, [people["installer"]], [people["admin"], people["designer"], people["books"]])
    _note(org, people["admin"], at(7, 1, 10, 15), "workflow_saved", "Сохранены правила доски «Кухни и шкафы»", object_type="board", object_id=kitchen.id)
    kitchen_labels = {"rush": Label.objects.create(board=kitchen, name="Ключи на руках", color="#c9372c")}
    kitchen_common = dict(org=org, board=kitchen, people=people, columns=kitchen_columns, labels=kitchen_labels)
    _tell(**kitchen_common, spec={
        "code": "КХ-022", "title": "Кухня на Петроградке",
        "description": "Софья ещё двигает мойку, в цех рано.",
        "customer": "Семья Лебедевых", "amount": 740000, "assignees": ["designer"],
        "path": [
            ("Замер", "measure", at(11, 15, 11, 0)),
            ("Проект", "designer", at(11, 22, 16, 0)),
        ],
        "comments": [("designer", at(12, 8, 19, 10), "Заказчик просит остров на 4 см уже. Пересчитываю столешницу.")],
    })
    _tell(**kitchen_common, spec={
        "code": "КХ-018", "title": "Гарнитур на Васильевский",
        "description": "Фасады в цехе, Максим довозит петли.",
        "customer": "ИП Новиков", "amount": 510000, "labels": ["rush"], "assignees": ["carpenter", "supply"],
        "due": datetime(2026, 12, 21).date(),
        "path": [
            ("Замер", "measure", at(10, 12, 10, 0)),
            ("Проект", "designer", at(10, 20, 15, 0)),
            ("Цех", "carpenter", at(11, 10, 9, 30)),
        ],
        "comments": [("supply", at(12, 5, 13, 0), "Петли Blum будут в понедельник, корпус уже стоит.")],
    })
    _tell(**kitchen_common, spec={
        "code": "КХ-011", "title": "Шкаф в спальню",
        "description": "Собрали в цехе в августе и поставили за день.",
        "customer": "Семья Ковалёвых", "amount": 96000, "assignees": ["installer"],
        "path": [
            ("Замер", "measure", at(8, 4, 11, 0)),
            ("Проект", "designer", at(8, 7, 15, 0)),
            ("Цех", "carpenter", at(8, 12, 10, 0)),
            ("Сборка", "assembler", at(8, 18, 14, 0)),
            ("Монтаж", "installer", at(8, 20, 12, 0)),
        ],
        "archive": ("installer", at(8, 20, 18, 30)),
    })
    _logins(org, people, [
        ("measure", at(7, 6, 8, 40)), ("carpenter", at(8, 11, 7, 55)), ("painter", at(9, 9, 8, 15)),
        ("designer", at(10, 14, 9, 30)), ("installer", at(11, 11, 8, 0)), ("admin", at(12, 2, 19, 5)),
        ("master", at(12, 10, 8, 25)),
    ])
    _failed(org, "measure", at(9, 30, 8, 4))
    return board


def _seed_plastic():
    org = Organization.objects.create(name="Пластик")
    people = _hire(org, [
        ("admin", "Кирилл", "Формов", "Администратор", True),
        ("operator", "Алина", "Гранулова", "Оператор линии", False),
        ("colorist", "Пётр", "Красов", "Колорист", False),
        ("packer", "Ольга", "Плёнкина", "Упаковщик", False),
        ("qc", "Игорь", "Литник", "Контролёр", False),
    ], at(6, 12, 9, 30))
    crew = list(people.values())
    board = _board(org, "Заказы пластмассы", "#5b4b8a", crew, at(6, 15, 10, 0), people["admin"])
    names = ["Заявка", "Смешение", "Литьё", "Контроль", "Упаковка"]
    columns = _columns(board, names)
    BoardField.objects.bulk_create([
        BoardField(board=board, key="customer", label="Заказчик", field_type="text", position=0, show_on_card=True),
        BoardField(board=board, key="amount", label="Сумма", field_type="money", position=1, show_on_card=True),
        BoardField(board=board, key="color_ok", label="Цвет утверждён", field_type="boolean", position=2, editor_user_ids=[people["colorist"].id], column_ids=[columns["Смешение"].id], show_on_card=True),
    ])
    _chain(
        board, columns, names,
        [[people["operator"]], [people["colorist"]], [people["operator"]], [people["qc"]]],
        [[people["admin"]], [people["colorist"]], [people["operator"]], [people["qc"]]],
    )
    _enable_archive(board, [people["packer"], people["qc"]], [people["admin"], people["qc"]])
    _note(org, people["admin"], at(6, 15, 10, 20), "workflow_saved", "Сохранены правила доски «Заказы пластмассы»", object_type="board", object_id=board.id)
    labels = {"rush": Label.objects.create(board=board, name="Линия занята", color="#c9372c")}
    common = dict(org=org, board=board, people=people, columns=columns, labels=labels)
    for code, title, customer, amount, closed, comment in (
        ("ПЛ-040", "Вёдра 10 л, 2 000 шт", "ООО «Тара-Север»", 180000, at(6, 29, 16, 0), "Партия уехала без возврата по цвету."),
        ("ПЛ-051", "Пробки для канистр", "ООО «ХимПром»", 96000, at(7, 24, 15, 20), "Резьба в допуске, Игорь подписал пачку."),
        ("ПЛ-060", "Контейнеры для кухни", "Сеть «Берёзка»", 240000, at(9, 16, 17, 0), "Крышки сели, цвет как на выкрасе."),
        ("ПЛ-066", "Крышки для банок, серия", "ООО «Консерв»", 150000, at(11, 6, 14, 40), "Ноябрь закрыли раньше срока."),
    ):
        _tell(**common, spec={
            "code": code, "title": title, "description": comment,
            "customer": customer, "amount": amount, "flags": {"color_ok": True},
            "assignees": ["packer"],
            "path": [
                ("Заявка", "admin", at(closed.month, max(1, closed.day - 10), 9, 30)),
                ("Смешение", "colorist", at(closed.month, max(1, closed.day - 7), 11, 0)),
                ("Литьё", "operator", at(closed.month, max(1, closed.day - 4), 8, 10)),
                ("Контроль", "qc", at(closed.month, max(1, closed.day - 1), 13, 0)),
                ("Упаковка", "packer", closed),
            ],
            "comments": [("qc", closed, comment)],
            "archive": ("packer", closed),
        })
    for spec in (
        {
            "code": "ПЛ-088", "title": "Крышки для вёдер, дозаказ",
            "description": "Заявка пришла вчера. Цвет ещё не мешали.",
            "customer": "ООО «Тара-Север»", "amount": 64000, "assignees": ["admin"],
            "path": [("Заявка", "admin", at(12, 9, 11, 45))],
            "comments": [("admin", at(12, 9, 11, 50), "Просят тот же серый, что в июне. Пётр, найди выкрас ПЛ-040.")],
        },
        {
            "code": "ПЛ-084", "title": "Канистры 5 л",
            "description": "Пётр мешает синий. В литьё нельзя, пока цвет не утверждён.",
            "customer": "ООО «ХимПром»", "amount": 210000, "labels": ["rush"], "assignees": ["colorist"],
            "due": datetime(2026, 12, 15).date(),
            "path": [
                ("Заявка", "admin", at(12, 3, 10, 0)),
                ("Смешение", "colorist", at(12, 5, 9, 20)),
            ],
            "comments": [("colorist", at(12, 8, 16, 40), "Первый замес темнее образца. Завтра сниму второй.")],
        },
        {
            "code": "ПЛ-079", "title": "Корпуса светильников",
            "description": "Цвет утверждён, Алина льёт вторую смену.",
            "customer": "ООО «СветДом»", "amount": 320000, "flags": {"color_ok": True},
            "assignees": ["operator"],
            "path": [
                ("Заявка", "admin", at(11, 18, 10, 0)),
                ("Смешение", "colorist", at(11, 20, 12, 0)),
                ("Литьё", "operator", at(11, 26, 8, 0)),
            ],
            "comments": [("operator", at(12, 9, 7, 30), "Пресс держит режим. Брак за смену — четыре штуки.")],
        },
        {
            "code": "ПЛ-071", "title": "Клипсы для упаковки",
            "description": "Отлиты. Игорь выборочно меряет посадку.",
            "customer": "ООО «Консерв»", "amount": 54000, "flags": {"color_ok": True},
            "assignees": ["qc"],
            "path": [
                ("Заявка", "admin", at(11, 10, 9, 0)),
                ("Смешение", "colorist", at(11, 12, 11, 0)),
                ("Литьё", "operator", at(11, 16, 8, 20)),
                ("Контроль", "qc", at(11, 28, 14, 0)),
            ],
            "comments": [("qc", at(12, 2, 15, 10), "Из ста штук две не садятся. Остальное можно паковать.")],
        },
        {
            "code": "ПЛ-068", "title": "Крышки для банок, довоз",
            "description": "Контроль пройден. Ольга закрывает коробки.",
            "customer": "ООО «Консерв»", "amount": 88000, "flags": {"color_ok": True},
            "assignees": ["packer"],
            "path": [
                ("Заявка", "admin", at(11, 21, 10, 0)),
                ("Смешение", "colorist", at(11, 22, 12, 0)),
                ("Литьё", "operator", at(11, 25, 8, 0)),
                ("Контроль", "qc", at(12, 1, 13, 0)),
                ("Упаковка", "packer", at(12, 6, 10, 30)),
            ],
            "comments": [("packer", at(12, 9, 15, 0), "Осталось две палеты. Машина заказчика в пятницу.")],
        },
    ):
        _tell(**common, spec=spec)
    _logins(org, people, [
        ("operator", at(7, 8, 7, 40)), ("colorist", at(8, 14, 8, 10)),
        ("qc", at(9, 17, 8, 0)), ("packer", at(10, 9, 8, 20)),
        ("admin", at(11, 13, 18, 30)), ("operator", at(12, 9, 7, 15)),
    ])
    _failed(org, "operator", at(10, 21, 7, 58))
    return board


@transaction.atomic
def seed_workshops():
    wipe_database()
    metal = _seed_metal()
    wood = _seed_wood()
    plastic = _seed_plastic()
    return metal, wood, plastic
