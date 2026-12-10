from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APITestCase

from apps.accounts.models import Membership, Organization, Role
from apps.boards.card_ops import CardError, update_card
from apps.boards.models import AuditEvent, Board, BoardMember, Card, CardFile
from apps.boards.seed import seed_demo
from apps.boards.studio import create_board
from apps.workflow.models import BoardField
from apps.workflow.services import MoveError, move_card

User = get_user_model()


class StudioTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Цех")
        self.admin = User.objects.create_user(username="admin", password="demo", display_name="Администратор")
        self.warehouse = User.objects.create_user(username="warehouse", password="demo", display_name="Склад")
        self.plant = User.objects.create_user(username="plant", password="demo", display_name="Директор завода")
        self.director = User.objects.create_user(username="director", password="demo", display_name="Директор")
        Membership.objects.create(user=self.admin, organization=self.org, is_admin=True, account="admin")
        Membership.objects.create(user=self.warehouse, organization=self.org, account="warehouse")
        Membership.objects.create(user=self.plant, organization=self.org, account="plant")
        Membership.objects.create(user=self.director, organization=self.org, account="director")

    def test_admin_creates_board_warehouse_does_not_see_it(self):
        self.client.force_authenticate(self.warehouse)
        denied = self.client.post("/api/boards/", {"title": "Секрет"}, format="json")
        self.assertEqual(denied.status_code, 403)

        self.client.force_authenticate(self.admin)
        created = self.client.post("/api/boards/", {"title": "Секрет"}, format="json")
        self.assertEqual(created.status_code, 200)
        secret = next(item for item in created.data if item["title"] == "Секрет")
        self.assertEqual(secret["column_count"], 3)
        self.assertEqual(secret["member_count"], 1)
        added = self.client.post(
            f"/api/boards/{secret['id']}/members/",
            {"user_id": self.warehouse.id, "role": "warehouse"},
            format="json",
        )
        self.assertEqual(added.status_code, 200)
        listed = self.client.get("/api/boards/")
        secret = next(item for item in listed.data if item["title"] == "Секрет")
        self.assertEqual(secret["member_count"], 2)
        removed = self.client.delete(f"/api/boards/{secret['id']}/members/{self.warehouse.id}/")
        self.assertEqual(removed.status_code, 200)

        self.client.force_authenticate(self.warehouse)
        hidden = self.client.get("/api/boards/")
        self.assertFalse(any(item["title"] == "Секрет" for item in hidden.data))
        blocked = self.client.get(f"/api/boards/{secret['id']}/")
        self.assertEqual(blocked.status_code, 403)

    def test_checkbox_waits_for_role_stage_and_previous_flag(self):
        board = create_board(user=self.admin, title="Сборка")
        BoardMember.objects.create(board=board, user=self.plant, role=Role.PLANT_DIRECTOR)
        BoardMember.objects.create(board=board, user=self.warehouse, role=Role.WAREHOUSE)
        BoardMember.objects.create(board=board, user=self.director, role=Role.DIRECTOR)
        columns = list(board.columns.order_by("position"))
        parts = BoardField.objects.create(
            board=board,
            key="parts_confirmed",
            label="Детали подтверждены",
            field_type="boolean",
            position=0,
            editor_user_ids=[self.plant.id],
            column_ids=[columns[1].id],
        )
        budget = BoardField.objects.create(
            board=board,
            key="budget_approved",
            label="Бюджет согласован",
            field_type="boolean",
            position=1,
            editor_user_ids=[self.director.id],
            column_ids=[columns[2].id],
            unlock_conditions=[{"type": "flag", "field": "parts_confirmed"}],
        )
        card = Card.objects.create(
            column=columns[0],
            title="Рама",
            position=0,
            field_values={"parts_confirmed": False, "budget_approved": False},
        )
        with self.assertRaises(CardError) as caught:
            update_card(user=self.warehouse, card=card, data={"field_values": {"parts_confirmed": True}})
        self.assertEqual(caught.exception.code, "field_locked")
        self.assertIn("Директор завода", caught.exception.message)

        card.column = columns[1]
        card.save(update_fields=["column"])
        update_card(user=self.plant, card=card, data={"field_values": {"parts_confirmed": True}})
        card.refresh_from_db()
        self.assertTrue(card.field_values["parts_confirmed"])

        card.column = columns[2]
        card.field_values = {"parts_confirmed": False, "budget_approved": False}
        card.save(update_fields=["column", "field_values"])
        with self.assertRaises(CardError) as caught:
            update_card(user=self.director, card=card, data={"field_values": {"budget_approved": True}})
        self.assertIn("сначала включите", caught.exception.message)
        self.assertTrue(parts.id and budget.id)

    def test_arrow_needs_assignee_due_and_label(self):
        board = create_board(user=self.admin, title="Срок")
        BoardMember.objects.create(board=board, user=self.warehouse, role=Role.WAREHOUSE)
        columns = list(board.columns.order_by("position"))
        from apps.workflow.models import Transition

        Transition.objects.create(
            board=board,
            from_column=columns[0],
            to_column=columns[1],
            allowed_roles=[Role.WAREHOUSE],
            allowed_user_ids=[self.warehouse.id],
            conditions=[{"type": "assignee_set"}, {"type": "due_set"}, {"type": "label_set"}],
        )
        card = Card.objects.create(column=columns[0], title="Пустая", position=0, field_values={})
        with self.assertRaises(MoveError) as caught:
            move_card(user=self.warehouse, card_id=card.id, to_column_id=columns[1].id, position=0)
        self.assertIn("нужен исполнитель", caught.exception.message)
        self.assertIn("нужен срок", caught.exception.message)
        self.assertIn("нужна метка", caught.exception.message)

    def test_seeded_parts_checkbox_is_locked_for_warehouse(self):
        seed_demo()
        card = Card.objects.get(code="ЗК-1055")
        master = User.objects.get(username="Металл:master")
        with self.assertRaises(CardError) as caught:
            update_card(
                user=master,
                card=card,
                data={"field_values": {**card.field_values, "metal_ok": True}},
            )
        self.assertEqual(caught.exception.code, "field_locked")

    def test_png_attaches_and_exe_is_refused(self):
        board = create_board(user=self.admin, title="Чертежи")
        column = board.columns.order_by("position").first()
        BoardField.objects.create(
            board=board, key="drawing", label="Чертёж", field_type="file", position=0, show_on_card=True
        )
        card = Card.objects.create(column=column, title="Корпус", position=0, field_values={})
        self.client.force_authenticate(self.admin)
        png = SimpleUploadedFile("plan.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, content_type="image/png")
        created = self.client.post(
            f"/api/cards/{card.id}/files/",
            {"field_key": "drawing", "file": png},
            format="multipart",
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(CardFile.objects.filter(card=card).count(), 1)
        shown = next(field for field in created.data["fields"] if field["key"] == "drawing")
        self.assertTrue(shown["show_on_card"])
        bad = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")
        denied = self.client.post(
            f"/api/cards/{card.id}/files/",
            {"field_key": "drawing", "file": bad},
            format="multipart",
        )
        self.assertEqual(denied.status_code, 400)

    def test_position_is_created_then_shown_with_the_person(self):
        self.client.force_authenticate(self.warehouse)
        denied = self.client.post("/api/positions/", {"name": "Мастер"}, format="json")
        self.assertEqual(denied.status_code, 403)

        self.client.force_authenticate(self.admin)
        created = self.client.post("/api/positions/", {"name": "Мастер"}, format="json")
        self.assertEqual(created.status_code, 201)
        person = self.client.post(
            "/api/people/",
            {
                "first_name": "Анна",
                "last_name": "Смирнова",
                "username": "anna",
                "password": "demo",
                "position_id": created.data["id"],
            },
            format="json",
        )
        self.assertEqual(person.status_code, 201)
        self.assertEqual(person.data["display_name"], "Анна Смирнова")
        self.assertEqual(person.data["position"], "Мастер")
        listed = self.client.get("/api/people/")
        anna = next(item for item in listed.data if item["account"] == "anna")
        self.assertEqual(anna["first_name"], "Анна")
        self.assertEqual(anna["last_name"], "Смирнова")
        self.assertEqual(anna["position"], "Мастер")
        duplicate = self.client.post("/api/positions/", {"name": "Мастер"}, format="json")
        self.assertEqual(duplicate.status_code, 400)

    def test_audit_records_board_login_and_hides_password(self):
        self.client.force_authenticate(self.admin)
        created = self.client.post("/api/boards/", {"title": "Журнал"}, format="json")
        self.assertEqual(created.status_code, 200)
        event = AuditEvent.objects.get(action="board_created")
        self.assertEqual(event.actor_id, self.admin.id)
        self.assertIn("Журнал", event.message)
        self.assertNotIn("password", event.payload)

        self.client.force_authenticate(None)
        denied = self.client.post(
            "/api/auth/login/",
            {"organization_id": self.org.id, "username": "admin", "password": "wrong-pass"},
            format="json",
        )
        self.assertEqual(denied.status_code, 401)
        failed = AuditEvent.objects.get(action="login_failed")
        self.assertEqual(failed.payload["account"], "admin")
        self.assertNotIn("wrong-pass", str(failed.payload))

        ok = self.client.post(
            "/api/auth/login/",
            {"organization_id": self.org.id, "username": "admin", "password": "demo"},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action="login", actor=self.admin).exists())

    def test_deleting_column_forgets_field_stage_and_arrows(self):
        from apps.workflow.models import Transition

        board = create_board(user=self.admin, title="Колонки")
        BoardMember.objects.create(board=board, user=self.warehouse)
        columns = list(board.columns.order_by("position"))
        field = BoardField.objects.create(
            board=board,
            key="sanded",
            label="Отшлифовано",
            field_type="boolean",
            position=0,
            column_ids=[columns[2].id],
            editor_user_ids=[self.warehouse.id],
        )
        Transition.objects.create(
            board=board,
            from_column=columns[1],
            to_column=columns[2],
            allowed_user_ids=[self.warehouse.id],
        )
        self.client.force_authenticate(self.admin)
        removed = self.client.delete(f"/api/columns/{columns[2].id}/")
        self.assertEqual(removed.status_code, 200)
        field.refresh_from_db()
        self.assertEqual(field.column_ids, [])
        self.assertFalse(Transition.objects.filter(to_column_id=columns[2].id).exists())

        saved = self.client.put(
            f"/api/boards/{board.id}/workflow/",
            {
                "fields": [{
                    "key": "sanded",
                    "label": "Отшлифовано",
                    "field_type": "boolean",
                    "column_ids": [columns[2].id],
                    "editor_user_ids": [self.warehouse.id],
                    "show_on_card": False,
                    "unlock_conditions": [],
                }],
                "transitions": [{
                    "from_column": columns[0].id,
                    "to_column": columns[1].id,
                    "allowed_user_ids": [self.warehouse.id],
                    "approval_user_ids": [],
                    "required_fields": [],
                    "conditions": [],
                    "require_comment": False,
                }],
            },
            format="json",
        )
        self.assertEqual(saved.status_code, 200)
        field.refresh_from_db()
        self.assertEqual(field.column_ids, [])
        self.assertTrue(Transition.objects.filter(board=board, from_column=columns[0], to_column=columns[1]).exists())

        leftover = list(board.columns.order_by("position"))
        self.assertEqual(self.client.delete(f"/api/columns/{leftover[0].id}/").status_code, 200)
        blocked = self.client.delete(f"/api/columns/{leftover[1].id}/")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("хотя бы одна", blocked.data["detail"])

    def test_dropping_a_file_field_removes_files_and_values(self):
        from apps.workflow.services import replace_workflow

        board = create_board(user=self.admin, title="Файлы")
        column = board.columns.order_by("position").first()
        columns = list(board.columns.order_by("position"))
        BoardField.objects.create(board=board, key="drawing", label="Чертёж", field_type="file", position=0)
        BoardField.objects.create(board=board, key="note", label="Заметка", field_type="text", position=1)
        card = Card.objects.create(
            column=column,
            title="Корпус",
            position=0,
            field_values={"drawing": "x", "note": "оставить"},
        )
        CardFile.objects.create(
            card=card,
            field_key="drawing",
            stored=SimpleUploadedFile("a.png", b"png", content_type="image/png"),
            original_name="a.png",
            content_type="image/png",
            size=3,
        )
        replace_workflow(
            board,
            [{"key": "note", "label": "Заметка", "field_type": "text"}],
            [{
                "from_column": columns[0].id,
                "to_column": columns[1].id,
                "allowed_user_ids": [self.admin.id],
            }],
            actor=self.admin,
        )
        self.assertFalse(CardFile.objects.filter(card=card).exists())
        card.refresh_from_db()
        self.assertEqual(card.field_values, {"note": "оставить"})

        BoardField.objects.create(board=board, key="scan", label="Скан", field_type="file", position=2)
        CardFile.objects.create(
            card=card,
            field_key="scan",
            stored=SimpleUploadedFile("b.png", b"png", content_type="image/png"),
            original_name="b.png",
            content_type="image/png",
            size=3,
        )
        replace_workflow(
            board,
            [
                {"key": "note", "label": "Заметка", "field_type": "text"},
                {"key": "scan", "label": "Скан", "field_type": "text"},
            ],
            [{
                "from_column": columns[0].id,
                "to_column": columns[1].id,
                "allowed_user_ids": [self.admin.id],
            }],
            actor=self.admin,
        )
        self.assertFalse(CardFile.objects.filter(card=card, field_key="scan").exists())

    def test_removed_member_is_no_longer_assignee(self):
        from apps.boards.studio import remove_board_member

        board = create_board(user=self.admin, title="Состав")
        BoardMember.objects.create(board=board, user=self.warehouse)
        column = board.columns.order_by("position").first()
        card = Card.objects.create(column=column, title="Деталь", position=0, field_values={})
        card.assignees.add(self.warehouse)
        remove_board_member(actor=self.admin, board=board, user_id=self.warehouse.id)
        self.assertFalse(card.assignees.filter(pk=self.warehouse.id).exists())

    def test_journal_shows_org_events_and_hides_them_from_worker(self):
        import logging

        self.client.force_authenticate(self.warehouse)
        denied = self.client.get("/api/logs/")
        self.assertEqual(denied.status_code, 403)

        self.client.force_authenticate(self.admin)
        created = self.client.post("/api/boards/", {"title": "Для журнала"}, format="json")
        self.assertEqual(created.status_code, 200)
        logging.getLogger("doska").error(
            "тестовый сбой журнала",
            extra={"organization_id": self.org.id, "request_id": "req-journal"},
        )
        failed = self.client.post(
            "/api/auth/login/",
            {"organization_id": self.org.id, "username": "admin", "password": "wrong-pass"},
            format="json",
        )
        self.assertEqual(failed.status_code, 401)
        page = self.client.get("/api/logs/")
        self.assertEqual(page.status_code, 200)
        levels = {item["level"] for item in page.data["entries"]}
        self.assertIn("info", levels)
        self.assertIn("warning", levels)
        self.assertIn("error", levels)
        error = next(item for item in page.data["entries"] if item["request_id"] == "req-journal")
        self.assertEqual(error["level"], "error")
        self.assertIn(page.data["date"], page.data["dates"])

    def test_archive_follows_the_last_column_and_keeps_history(self):
        from apps.boards.models import Activity
        from apps.boards.studio import remove_board_member

        board = create_board(user=self.admin, title="Сдача")
        BoardMember.objects.create(board=board, user=self.warehouse)
        BoardMember.objects.create(board=board, user=self.director)
        self.client.force_authenticate(self.admin)
        saved = self.client.put(
            f"/api/boards/{board.id}/workflow/",
            {
                "fields": [],
                "transitions": [],
                "archive": {
                    "enabled": True,
                    "user_ids": [self.warehouse.id, 999999],
                    "viewer_ids": [self.director.id],
                },
            },
            format="json",
        )
        self.assertEqual(saved.status_code, 200)
        board.refresh_from_db()
        self.assertTrue(board.archive_enabled)
        self.assertEqual(board.archive_user_ids, [self.warehouse.id])
        self.assertEqual(board.archive_viewer_ids, [self.director.id])

        columns = list(board.columns.order_by("position", "id"))
        first, last = columns[0], columns[-1]
        early = Card.objects.create(column=first, title="Рано", position=0)
        done = Card.objects.create(column=last, title="Готово", position=0)
        Activity.objects.create(card=done, actor=self.admin, kind=Activity.Kind.CREATED, payload={})

        self.client.force_authenticate(self.warehouse)
        too_soon = self.client.post(f"/api/cards/{early.id}/archive/")
        self.assertEqual(too_soon.status_code, 400)
        self.assertIn("последней стадии", too_soon.data["detail"])
        archived = self.client.post(f"/api/cards/{done.id}/archive/")
        self.assertEqual(archived.status_code, 200)
        visible = [card["id"] for column in archived.data["columns"] for card in column["cards"]]
        self.assertNotIn(done.id, visible)
        self.assertEqual(archived.data["archive"], [])
        with self.assertRaises(MoveError):
            move_card(user=self.admin, card_id=done.id, to_column_id=first.id, position=0)

        waiting = Card.objects.create(column=last, title="Ждёт кладовщика", position=1)
        self.client.force_authenticate(self.director)
        self.assertEqual(self.client.post(f"/api/cards/{waiting.id}/archive/").status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(f"/api/cards/{waiting.id}/archive/").status_code, 200)
        self.client.force_authenticate(self.director)
        viewed = self.client.get(f"/api/boards/{board.id}/")
        stored = next(item for item in viewed.data["archive"] if item["id"] == done.id)
        self.assertEqual(stored["archived_column_name"], last.name)
        self.assertIn("created", [item["kind"] for item in stored["activities"]])
        self.assertIn("archived", [item["kind"] for item in stored["activities"]])

        self.client.force_authenticate(self.admin)
        self.assertTrue(any(item["id"] == done.id for item in self.client.get(f"/api/boards/{board.id}/").data["archive"]))
        added = self.client.post(f"/api/boards/{board.id}/columns/", {"name": "Сдача"}, format="json")
        self.assertEqual(added.status_code, 200)
        new_last = added.data["columns"][-1]
        self.assertEqual(new_last["name"], "Сдача")
        self.assertNotEqual(new_last["id"], last.id)

        self.client.force_authenticate(self.warehouse)
        stayed = self.client.post(f"/api/cards/{early.id}/archive/")
        self.assertEqual(stayed.status_code, 400)
        self.assertIn("Сдача", stayed.data["detail"])
        finished = Card.objects.create(column_id=new_last["id"], title="Сдано", position=0)
        self.assertEqual(self.client.post(f"/api/cards/{finished.id}/archive/").status_code, 200)

        self.client.force_authenticate(self.admin)
        removed = self.client.delete(f"/api/columns/{last.id}/")
        self.assertEqual(removed.status_code, 200)
        kept = next(item for item in removed.data["archive"] if item["id"] == done.id)
        self.assertEqual(kept["archived_column_name"], last.name)
        self.assertTrue(any(item["kind"] == "archived" for item in kept["activities"]))
        self.assertNotIn(last.id, [column["id"] for column in removed.data["columns"]])
        self.assertEqual(removed.data["columns"][-1]["name"], "Сдача")

        order = [column["id"] for column in removed.data["columns"]]
        rotated = order[1:] + order[:1]
        shuffled = self.client.post(
            f"/api/boards/{board.id}/columns/reorder/",
            {"ids": rotated},
            format="json",
        )
        self.assertEqual(shuffled.status_code, 200)
        self.assertEqual(shuffled.data["columns"][-1]["id"], order[0])
        parked = Card.objects.create(column_id=order[1], title="Не последняя", position=1)
        tail = Card.objects.create(column_id=order[0], title="Теперь последняя", position=0)
        self.client.force_authenticate(self.warehouse)
        self.assertEqual(self.client.post(f"/api/cards/{parked.id}/archive/").status_code, 400)
        self.assertEqual(self.client.post(f"/api/cards/{tail.id}/archive/").status_code, 200)

        board.archive_enabled = False
        board.save(update_fields=["archive_enabled"])
        blocked = self.client.post(f"/api/cards/{early.id}/archive/")
        self.assertEqual(blocked.status_code, 400)
        self.client.force_authenticate(self.director)
        remembered = self.client.get(f"/api/boards/{board.id}/")
        self.assertTrue(any(item["id"] == done.id for item in remembered.data["archive"]))

        remove_board_member(actor=self.admin, board=board, user_id=self.warehouse.id)
        board.refresh_from_db()
        self.assertNotIn(self.warehouse.id, board.archive_user_ids)
        self.assertEqual(board.archive_viewer_ids, [self.director.id])
