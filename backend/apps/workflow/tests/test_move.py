from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.accounts.models import Membership, Organization, Role
from apps.boards.models import Board, BoardMember, Card, Checklist, ChecklistItem, Column, Comment
from apps.boards.seed import seed_demo
from apps.workflow.models import Approval, BoardField, Transition
from apps.workflow.services import MoveError, WorkflowError, approve_card, move_card, replace_workflow

User = get_user_model()


def make_user(org, username, role):
    user = User.objects.create_user(
        username=username,
        password="demo",
        display_name=username,
    )
    Membership.objects.create(user=user, organization=org, role=role)
    return user


class MoveServiceTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Тест")
        self.admin = make_user(self.org, "admin", Role.ADMIN)
        self.warehouse = make_user(self.org, "warehouse", Role.WAREHOUSE)
        self.director = make_user(self.org, "director", Role.DIRECTOR)
        self.accountant = make_user(self.org, "accountant", Role.ACCOUNTANT)
        self.outsider = User.objects.create_user(username="outsider", password="demo")
        self.board = Board.objects.create(organization=self.org, title="Тест")
        for user, role in (
            (self.admin, Role.ADMIN),
            (self.warehouse, Role.WAREHOUSE),
            (self.director, Role.DIRECTOR),
            (self.accountant, Role.ACCOUNTANT),
        ):
            BoardMember.objects.create(board=self.board, user=user, role=role)
        self.columns = [
            Column.objects.create(board=self.board, name=name, position=index)
            for index, name in enumerate(["Заявка", "Склад", "Бюджет"])
        ]
        BoardField.objects.create(
            board=self.board,
            key="parts_confirmed",
            label="Детали подтверждены",
            field_type="boolean",
            position=0,
        )
        BoardField.objects.create(
            board=self.board, key="amount", label="Сумма", field_type="money", position=1
        )
        Transition.objects.create(
            board=self.board,
            from_column=self.columns[0],
            to_column=self.columns[1],
            allowed_roles=[Role.WAREHOUSE],
            required_fields=["parts_confirmed"],
        )
        Transition.objects.create(
            board=self.board,
            from_column=self.columns[1],
            to_column=self.columns[0],
            allowed_roles=[Role.WAREHOUSE],
            require_comment=True,
        )
        Transition.objects.create(
            board=self.board,
            from_column=self.columns[1],
            to_column=self.columns[2],
            allowed_roles=[Role.DIRECTOR],
            required_fields=["amount"],
        )
        self.card = Card.objects.create(
            column=self.columns[0],
            title="Корпус",
            position=0,
            field_values={"parts_confirmed": False},
        )
        self.second = Card.objects.create(column=self.columns[0], title="Вал", position=1)

    def test_blocks_until_required_flag_is_set(self):
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=self.warehouse,
                card_id=self.card.id,
                to_column_id=self.columns[1].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "fields_required")
        self.card.field_values = {"parts_confirmed": True}
        self.card.save(update_fields=["field_values"])
        moved = move_card(
            user=self.warehouse,
            card_id=self.card.id,
            to_column_id=self.columns[1].id,
            position=0,
        )
        self.assertEqual(moved.column_id, self.columns[1].id)

    def test_other_role_cannot_take_warehouse_transition(self):
        self.card.field_values = {"parts_confirmed": True}
        self.card.save(update_fields=["field_values"])
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=self.accountant,
                card_id=self.card.id,
                to_column_id=self.columns[1].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "role_forbidden")
        self.assertIn("Бухгалтер", caught.exception.message)

    def test_return_requires_comment_and_stores_it(self):
        self.card.column = self.columns[1]
        self.card.field_values = {"parts_confirmed": True}
        self.card.save(update_fields=["column", "field_values"])
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=self.warehouse,
                card_id=self.card.id,
                to_column_id=self.columns[0].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "comment_required")
        move_card(
            user=self.warehouse,
            card_id=self.card.id,
            to_column_id=self.columns[0].id,
            position=0,
            comment="Вернули: не хватает чертежа",
        )
        self.assertTrue(
            Comment.objects.filter(card=self.card, body="Вернули: не хватает чертежа").exists()
        )

    def test_money_field_must_be_positive(self):
        self.card.column = self.columns[1]
        self.card.field_values = {"amount": 0}
        self.card.save(update_fields=["column", "field_values"])
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=self.director,
                card_id=self.card.id,
                to_column_id=self.columns[2].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "fields_required")

    def test_admin_can_skip_rules(self):
        moved = move_card(
            user=self.admin,
            card_id=self.card.id,
            to_column_id=self.columns[2].id,
            position=0,
        )
        self.assertEqual(moved.column_id, self.columns[2].id)

    def test_reorder_inside_column_does_not_need_a_transition(self):
        moved = move_card(
            user=self.accountant,
            card_id=self.card.id,
            to_column_id=self.columns[0].id,
            position=1,
        )
        self.assertEqual(moved.position, 1)
        self.assertEqual(moved.column_id, self.columns[0].id)
        self.second.refresh_from_db()
        self.assertEqual(self.second.position, 0)

    def test_outsider_is_rejected(self):
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=self.outsider,
                card_id=self.card.id,
                to_column_id=self.columns[0].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "not_member")

    def test_api_returns_forbidden_message(self):
        self.card.field_values = {"parts_confirmed": True}
        self.card.save(update_fields=["field_values"])
        self.client.force_authenticate(self.accountant)
        response = self.client.post(
            f"/api/cards/{self.card.id}/move/",
            {"column_id": self.columns[1].id, "position": 0},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "role_forbidden")
        self.assertIn("нельзя", response.data["detail"])

    def test_workflow_rejects_unknown_required_field(self):
        with self.assertRaises(WorkflowError):
            replace_workflow(
                self.board,
                [{"key": "customer", "label": "Заказчик", "field_type": "text"}],
                [
                    {
                        "from_column": self.columns[0].id,
                        "to_column": self.columns[1].id,
                        "allowed_roles": [Role.WAREHOUSE],
                        "require_comment": False,
                        "required_fields": ["missing"],
                    }
                ],
            )


class SeedRuleTests(APITestCase):
    def test_seeded_factory_flow(self):
        board = seed_demo()
        columns = {column.name: column for column in board.columns.all()}
        warehouse = User.objects.get(username="warehouse")
        accountant = User.objects.get(username="accountant")
        plant = User.objects.get(username="plant_director")
        incoming = Card.objects.get(code="ЗК-1042")
        move_card(
            user=warehouse,
            card_id=incoming.id,
            to_column_id=columns["Проверка склада"].id,
            position=0,
        )
        incoming.refresh_from_db()
        self.assertEqual(incoming.column_id, columns["Проверка склада"].id)

        with self.assertRaises(MoveError) as caught:
            move_card(
                user=accountant,
                card_id=incoming.id,
                to_column_id=columns["Подтверждение деталей"].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "role_forbidden")

        parts = Card.objects.get(code="ЗК-1055")
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=plant,
                card_id=parts.id,
                to_column_id=columns["Согласование бюджета"].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "fields_required")
        parts.field_values = {**parts.field_values, "parts_confirmed": True}
        parts.save(update_fields=["field_values"])
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=plant,
                card_id=parts.id,
                to_column_id=columns["Согласование бюджета"].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "arrow_closed")
        self.assertIn("больше", caught.exception.message)
        move_card(
            user=plant,
            card_id=parts.id,
            to_column_id=columns["В производстве"].id,
            position=0,
        )
        parts.refresh_from_db()
        self.assertEqual(parts.column_id, columns["В производстве"].id)

        closing = Card.objects.get(code="ЗК-1011")
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=accountant,
                card_id=closing.id,
                to_column_id=columns["Заказ закрыт"].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "comment_required")
        move_card(
            user=accountant,
            card_id=closing.id,
            to_column_id=columns["Заказ закрыт"].id,
            position=0,
            comment="Оплата поступила",
        )
        closing.refresh_from_db()
        self.assertEqual(closing.column_id, columns["Заказ закрыт"].id)

    def test_seeded_fork_and_two_signatures(self):
        board = seed_demo()
        columns = {column.name: column for column in board.columns.all()}
        plant = User.objects.get(username="plant_director")
        director = User.objects.get(username="director")
        frame = Card.objects.get(code="ЗК-1033")
        bolts = Card.objects.get(code="ЗК-1060")

        move_card(
            user=plant,
            card_id=bolts.id,
            to_column_id=columns["В производстве"].id,
            position=0,
        )
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=plant,
                card_id=frame.id,
                to_column_id=columns["В производстве"].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "fields_required")

        frame.field_values = {**frame.field_values, "parts_confirmed": True}
        frame.save(update_fields=["field_values"])
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=plant,
                card_id=frame.id,
                to_column_id=columns["В производстве"].id,
                position=0,
            )
        self.assertEqual(caught.exception.code, "arrow_closed")
        move_card(
            user=plant,
            card_id=frame.id,
            to_column_id=columns["Согласование бюджета"].id,
            position=0,
        )
        frame.refresh_from_db()
        self.assertEqual(frame.column_id, columns["Согласование бюджета"].id)

        with self.assertRaises(MoveError) as caught:
            move_card(
                user=director,
                card_id=frame.id,
                to_column_id=columns["В производстве"].id,
                position=0,
            )
        self.assertIn("Директор завода", caught.exception.message)
        self.assertIn("Директор", caught.exception.message)

        approve_card(user=plant, card_id=frame.id)
        with self.assertRaises(MoveError) as caught:
            move_card(
                user=director,
                card_id=frame.id,
                to_column_id=columns["В производстве"].id,
                position=0,
            )
        self.assertIn("не хватает подписи: Директор", caught.exception.message)
        self.assertNotIn("Директор завода", caught.exception.message)

        approve_card(user=director, card_id=frame.id)
        move_card(
            user=director,
            card_id=frame.id,
            to_column_id=columns["В производстве"].id,
            position=0,
        )
        frame.refresh_from_db()
        self.assertEqual(frame.column_id, columns["В производстве"].id)
        self.assertEqual(Approval.objects.filter(card=frame).count(), 0)


class ArrowConditionTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Порог")
        self.plant = make_user(self.org, "plant", Role.PLANT_DIRECTOR)
        self.director = make_user(self.org, "boss", Role.DIRECTOR)
        self.worker = make_user(self.org, "hand", Role.WORKER)
        self.board = Board.objects.create(organization=self.org, title="Порог")
        for user, role in (
            (self.plant, Role.PLANT_DIRECTOR),
            (self.director, Role.DIRECTOR),
            (self.worker, Role.WORKER),
        ):
            BoardMember.objects.create(board=self.board, user=user, role=role)
        self.parts = Column.objects.create(board=self.board, name="Детали", position=0)
        self.budget = Column.objects.create(board=self.board, name="Бюджет", position=1)
        self.production = Column.objects.create(board=self.board, name="Цех", position=2)
        BoardField.objects.create(
            board=self.board, key="amount", label="Сумма", field_type="money", position=0
        )
        BoardField.objects.create(
            board=self.board,
            key="parts_confirmed",
            label="Детали подтверждены",
            field_type="boolean",
            position=1,
        )
        Transition.objects.create(
            board=self.board,
            from_column=self.parts,
            to_column=self.production,
            allowed_roles=[Role.PLANT_DIRECTOR],
            required_fields=["parts_confirmed"],
            conditions=[{"type": "money_lte", "field": "amount", "value": 500000}],
        )
        Transition.objects.create(
            board=self.board,
            from_column=self.parts,
            to_column=self.budget,
            allowed_roles=[Role.PLANT_DIRECTOR],
            required_fields=["parts_confirmed"],
            conditions=[{"type": "money_gt", "field": "amount", "value": 500000}],
        )
        Transition.objects.create(
            board=self.board,
            from_column=self.budget,
            to_column=self.production,
            allowed_roles=[Role.DIRECTOR, Role.PLANT_DIRECTOR],
            approval_roles=[Role.PLANT_DIRECTOR, Role.DIRECTOR],
            conditions=[{"type": "checklist_done"}],
        )
        self.small = Card.objects.create(
            column=self.parts,
            title="Болты",
            position=0,
            field_values={"amount": 86000, "parts_confirmed": True},
        )
        self.large = Card.objects.create(
            column=self.parts,
            title="Рама",
            position=1,
            field_values={"amount": 2100000, "parts_confirmed": True},
        )

    def test_threshold_opens_one_branch(self):
        move_card(user=self.plant, card_id=self.small.id, to_column_id=self.production.id, position=0)
        self.small.refresh_from_db()
        self.assertEqual(self.small.column_id, self.production.id)

        with self.assertRaises(MoveError) as caught:
            move_card(user=self.plant, card_id=self.large.id, to_column_id=self.production.id, position=0)
        self.assertEqual(caught.exception.code, "arrow_closed")
        self.assertIn("нужна сумма не больше 500 000", caught.exception.message)

        move_card(user=self.plant, card_id=self.large.id, to_column_id=self.budget.id, position=0)
        self.large.refresh_from_db()
        self.assertEqual(self.large.column_id, self.budget.id)

    def test_second_signature_and_checklist(self):
        move_card(user=self.plant, card_id=self.large.id, to_column_id=self.budget.id, position=0)
        checklist = Checklist.objects.create(card=self.large, title="Состав", position=0)
        ChecklistItem.objects.create(checklist=checklist, text="Рама", done=False, position=0)

        ChecklistItem.objects.filter(checklist=checklist).update(done=True)
        with self.assertRaises(MoveError) as caught:
            move_card(user=self.director, card_id=self.large.id, to_column_id=self.production.id, position=0)
        self.assertIn("не хватает подписи: Директор завода, Директор", caught.exception.message)

        approve_card(user=self.plant, card_id=self.large.id)
        with self.assertRaises(MoveError) as caught:
            move_card(user=self.director, card_id=self.large.id, to_column_id=self.production.id, position=0)
        self.assertIn("не хватает подписи: Директор", caught.exception.message)
        self.assertNotIn("Директор завода", caught.exception.message)

        approve_card(user=self.director, card_id=self.large.id)
        ChecklistItem.objects.filter(checklist=checklist).update(done=False)
        with self.assertRaises(MoveError) as caught:
            move_card(user=self.director, card_id=self.large.id, to_column_id=self.production.id, position=0)
        self.assertIn("закройте все пункты чеклиста", caught.exception.message)
        self.assertNotIn("подписи", caught.exception.message)

        ChecklistItem.objects.filter(checklist=checklist).update(done=True)
        move_card(user=self.director, card_id=self.large.id, to_column_id=self.production.id, position=0)
        self.large.refresh_from_db()
        self.assertEqual(self.large.column_id, self.production.id)
        self.assertFalse(Approval.objects.filter(card=self.large).exists())

    def test_stranger_cannot_sign(self):
        move_card(user=self.plant, card_id=self.large.id, to_column_id=self.budget.id, position=0)
        with self.assertRaises(MoveError) as caught:
            approve_card(user=self.worker, card_id=self.large.id)
        self.assertEqual(caught.exception.code, "approval_forbidden")

    def test_replace_workflow_stores_threshold(self):
        replace_workflow(
            self.board,
            [
                {"key": "amount", "label": "Сумма", "field_type": "money"},
                {"key": "parts_confirmed", "label": "Детали подтверждены", "field_type": "boolean"},
            ],
            [
                {
                    "from_column": self.parts.id,
                    "to_column": self.production.id,
                    "allowed_roles": [Role.PLANT_DIRECTOR],
                    "conditions": [{"type": "money_gt", "field": "amount", "value": 500000}],
                    "approval_roles": [Role.DIRECTOR],
                }
            ],
        )
        rule = Transition.objects.get(from_column=self.parts, to_column=self.production)
        self.assertEqual(rule.conditions, [{"type": "money_gt", "field": "amount", "value": 500000}])
        self.assertEqual(rule.approval_roles, [Role.DIRECTOR])

        with self.assertRaises(WorkflowError):
            replace_workflow(
                self.board,
                [{"key": "amount", "label": "Сумма", "field_type": "money"}],
                [
                    {
                        "from_column": self.parts.id,
                        "to_column": self.budget.id,
                        "allowed_roles": [Role.PLANT_DIRECTOR],
                        "conditions": [{"type": "money_gt", "field": "missing", "value": 1}],
                    }
                ],
            )
