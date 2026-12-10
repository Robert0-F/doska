from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APITestCase

from apps.accounts.models import Membership, Organization
from apps.boards.models import AuditEvent, Board, Card
from apps.workflow.models import BoardField


def register(client, name="Стекло", account="admin", password="demo"):
    return client.post(
        "/api/organizations/",
        {
            "name": name,
            "first_name": "Анна",
            "last_name": "Стеклова",
            "position_name": "Администратор",
            "account": account,
            "password": password,
        },
        format="json",
    )


class OrganizationFlowTests(APITestCase):
    def auth(self, response):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return response.data["user"]

    def test_registration_creates_admin_and_does_not_store_password(self):
        created = register(self.client)
        self.assertEqual(created.status_code, 201)
        user = created.data["user"]
        self.assertEqual(user["organization"], "Стекло")
        self.assertTrue(user["is_admin"])
        self.assertEqual(user["account"], "admin")
        self.assertEqual(user["position"], "Администратор")
        self.assertNotIn("password", created.data)
        self.assertNotIn("demo", str(AuditEvent.objects.get(action="organization_registered").payload))

        listed = self.client.get("/api/organizations/")
        self.assertTrue(any(item["name"] == "Стекло" for item in listed.data))
        people = self.client.get(f"/api/organizations/{user['organization_id']}/people/")
        self.assertEqual(people.data[0]["account"], "admin")
        self.assertNotIn("password", people.data[0])

        me = self.client.get("/api/me/", HTTP_AUTHORIZATION=f"Bearer {created.data['access']}")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["display_name"], "Анна Стеклова")

    def test_bad_registration_is_refused(self):
        self.assertEqual(register(self.client).status_code, 201)
        again = register(self.client)
        self.assertEqual(again.status_code, 400)
        self.assertIn("уже есть", again.data["detail"])

        empty = self.client.post("/api/organizations/", {"name": "  "}, format="json")
        self.assertEqual(empty.status_code, 400)
        short = register(self.client, name="Короткий", password="123")
        self.assertEqual(short.status_code, 400)
        self.assertIn("Пароль", short.data["detail"])

    def test_same_login_in_two_organizations_is_two_people(self):
        first = register(self.client, name="Первая")
        second = register(self.client, name="Вторая")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(first.data["user"]["id"], second.data["user"]["id"])

        wrong = self.client.post(
            "/api/auth/login/",
            {"organization_id": first.data["user"]["organization_id"], "username": "admin", "password": "secret-pass"},
            format="json",
        )
        self.assertEqual(wrong.status_code, 401)
        failed = AuditEvent.objects.filter(action="login_failed").latest("id")
        self.assertNotIn("secret-pass", str(failed.payload))
        self.assertEqual(failed.organization_id, first.data["user"]["organization_id"])

        ok = self.client.post(
            "/api/auth/login/",
            {"organization_id": second.data["user"]["organization_id"], "username": "admin", "password": "demo"},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.data["user"]["organization"], "Вторая")

    def test_admin_builds_a_board_and_a_colleague_joins_it(self):
        admin = self.auth(register(self.client))
        position = self.client.post("/api/positions/", {"name": "Сборщик"}, format="json")
        self.assertEqual(position.status_code, 201)
        duplicate = self.client.post("/api/positions/", {"name": "Сборщик"}, format="json")
        self.assertEqual(duplicate.status_code, 400)

        colleague = self.client.post(
            "/api/people/",
            {
                "first_name": "Игорь",
                "last_name": "Клей",
                "username": "glue",
                "password": "demo",
                "position_id": position.data["id"],
            },
            format="json",
        )
        self.assertEqual(colleague.status_code, 201)
        self.assertEqual(colleague.data["account"], "glue")
        self.assertEqual(colleague.data["position"], "Сборщик")
        self.assertFalse(colleague.data["is_admin"])
        self.assertNotIn("demo", str(colleague.data))
        taken = self.client.post(
            "/api/people/",
            {
                "first_name": "Пётр",
                "last_name": "Второй",
                "username": "glue",
                "password": "demo",
                "position_id": position.data["id"],
            },
            format="json",
        )
        self.assertEqual(taken.status_code, 400)
        self.assertIn("логин", taken.data["detail"])

        denied_board = self.client.post("/api/boards/", {"title": ""}, format="json")
        self.assertEqual(denied_board.status_code, 400)
        boards = self.client.post("/api/boards/", {"title": "Стеклопакеты"}, format="json")
        self.assertEqual(boards.status_code, 200)
        board = next(item for item in boards.data if item["title"] == "Стеклопакеты")
        self.assertEqual(board["column_count"], 3)
        self.assertEqual(board["member_count"], 1)

        self.client.credentials()
        worker_login = self.client.post(
            "/api/auth/login/",
            {"organization_id": admin["organization_id"], "username": "glue", "password": "demo"},
            format="json",
        )
        self.assertEqual(worker_login.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {worker_login.data['access']}")
        self.assertEqual(self.client.get("/api/boards/").data, [])
        self.assertEqual(self.client.post("/api/boards/", {"title": "Чужая"}, format="json").status_code, 403)
        self.assertEqual(self.client.get(f"/api/boards/{board['id']}/").status_code, 403)
        self.assertEqual(self.client.get("/api/logs/").status_code, 403)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {register(self.client, name='Другая').data['access']}")
        foreign_people = [item["account"] for item in self.client.get("/api/people/").data]
        self.assertNotIn("glue", foreign_people)

        self.auth_as(admin)
        added = self.client.post(
            f"/api/boards/{board['id']}/members/",
            {"user_id": colleague.data["id"]},
            format="json",
        )
        self.assertEqual(added.status_code, 200)
        self.assertTrue(any(member["id"] == colleague.data["id"] for member in added.data["members"]))

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {worker_login.data['access']}")
        visible = self.client.get("/api/boards/")
        self.assertEqual([item["title"] for item in visible.data], ["Стеклопакеты"])
        opened = self.client.get(f"/api/boards/{board['id']}/")
        self.assertEqual(opened.status_code, 200)
        self.assertFalse(opened.data["is_admin"])
        self.assertEqual([column["name"] for column in opened.data["columns"]], ["Новые", "В работе", "Готово"])

    def auth_as(self, user):
        login = self.client.post(
            "/api/auth/login/",
            {"organization_id": user["organization_id"], "username": user["account"], "password": "demo"},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

    def test_cards_columns_and_archive_on_a_new_board(self):
        admin = self.auth(register(self.client, name="Рамы"))
        board_id = next(item["id"] for item in self.client.post("/api/boards/", {"title": "Рамы"}, format="json").data if item["title"] == "Рамы")
        board = self.client.get(f"/api/boards/{board_id}/").data
        first, _middle, last = board["columns"]

        created = self.client.post(
            f"/api/boards/{board_id}/cards/",
            {"column_id": first["id"], "title": "Рама 12"},
            format="json",
        )
        self.assertEqual(created.status_code, 200)
        card = next(item for column in created.data["columns"] if column["id"] == first["id"] for item in column["cards"])
        self.assertTrue(card["code"].startswith("ЗК-"))
        self.assertTrue(card["created_at"])
        self.assertIsNone(card["archived_at"])

        commented = self.client.post(f"/api/cards/{card['id']}/comments/", {"body": "Стекло пришло"}, format="json")
        self.assertEqual(commented.status_code, 200)
        fresh = next(item for column in commented.data["columns"] for item in column["cards"] if item["id"] == card["id"])
        self.assertEqual(fresh["comments"][0]["body"], "Стекло пришло")

        listed = self.client.post(f"/api/cards/{card['id']}/checklists/", {"title": "Состав"}, format="json")
        checklist = next(item for column in listed.data["columns"] for item in column["cards"] if item["id"] == card["id"])["checklists"][0]
        item = self.client.post(f"/api/checklists/{checklist['id']}/items/", {"text": "Уплотнитель"}, format="json")
        point = next(entry for column in item.data["columns"] for entry in column["cards"] if entry["id"] == card["id"])["checklists"][0]["items"][0]
        done = self.client.patch(f"/api/checklist-items/{point['id']}/", {"done": True}, format="json")
        self.assertTrue(next(entry for column in done.data["columns"] for entry in column["cards"] if entry["id"] == card["id"])["checklists"][0]["items"][0]["done"])

        renamed = self.client.patch(f"/api/columns/{last['id']}/", {"name": "Сдано"}, format="json")
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.data["columns"][-1]["name"], "Сдано")
        blocked = self.client.delete(f"/api/columns/{first['id']}/")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("перенесите", blocked.data["detail"])

        moved = self.client.post(f"/api/cards/{card['id']}/move/", {"column_id": renamed.data["columns"][-1]["id"], "position": 0}, format="json")
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(
            [column["name"] for column in moved.data["columns"] if any(item["id"] == card["id"] for item in column["cards"])],
            ["Сдано"],
        )

        rules = self.client.put(
            f"/api/boards/{board_id}/workflow/",
            {
                "fields": [],
                "transitions": [],
                "archive": {"enabled": True, "user_ids": [], "viewer_ids": []},
            },
            format="json",
        )
        self.assertEqual(rules.status_code, 200)
        self.assertTrue(rules.data["archive_enabled"])
        self.assertTrue(rules.data["can_archive"])
        self.assertTrue(rules.data["can_view_archive"])
        early = self.client.post(
            f"/api/boards/{board_id}/cards/",
            {"column_id": first["id"], "title": "Рано"},
            format="json",
        )
        early_card = next(item for column in early.data["columns"] if column["id"] == first["id"] for item in column["cards"])
        too_soon = self.client.post(f"/api/cards/{early_card['id']}/archive/")
        self.assertEqual(too_soon.status_code, 400)

        archived = self.client.post(f"/api/cards/{card['id']}/archive/")
        self.assertEqual(archived.status_code, 200)
        self.assertFalse(any(item["id"] == card["id"] for column in archived.data["columns"] for item in column["cards"]))
        stored = archived.data["archive"][0]
        self.assertEqual(stored["id"], card["id"])
        self.assertEqual(stored["archived_column_name"], "Сдано")
        self.assertTrue(stored["archived_at"])
        self.assertTrue(stored["created_at"])
        self.assertTrue(any(item["kind"] == "archived" for item in stored["activities"]))

        added = self.client.post(f"/api/boards/{board_id}/columns/", {"name": "Установка"}, format="json")
        self.assertEqual(added.data["columns"][-1]["name"], "Установка")
        refused = self.client.post(f"/api/cards/{early_card['id']}/archive/")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("Установка", refused.data["detail"])
        still = self.client.get(f"/api/boards/{board_id}/")
        self.assertEqual(still.data["archive"][0]["archived_column_name"], "Сдано")
        columns = still.data["columns"]
        while len(columns) > 1:
            empty = next((column for column in columns if column["cards"] == []), None)
            self.assertIsNotNone(empty)
            removed = self.client.delete(f"/api/columns/{empty['id']}/")
            self.assertEqual(removed.status_code, 200, removed.data)
            columns = removed.data["columns"]
        blocked_last = self.client.delete(f"/api/columns/{columns[0]['id']}/")
        self.assertEqual(blocked_last.status_code, 400)
        final = self.client.get(f"/api/boards/{board_id}/")
        self.assertEqual(len(final.data["columns"]), 1)
        self.assertEqual(final.data["archive"][0]["id"], card["id"])
        self.assertEqual(final.data["archive"][0]["archived_column_name"], "Сдано")

        journal = self.client.get("/api/logs/")
        self.assertEqual(journal.status_code, 200)
        self.assertTrue(any("Рамы" in item["message"] for item in journal.data["entries"]))
        self.assertTrue(all("demo" not in item["message"] for item in journal.data["entries"]))
        self.assertEqual(admin["organization"], "Рамы")

    def test_position_with_people_and_org_admin_stay(self):
        self.auth(register(self.client, name="Петли"))
        position = self.client.post("/api/positions/", {"name": "Мастер"}, format="json")
        person = self.client.post(
            "/api/people/",
            {
                "first_name": "Олег",
                "last_name": "Петля",
                "username": "oleg",
                "password": "demo",
                "position_id": position.data["id"],
            },
            format="json",
        )
        self.assertEqual(person.status_code, 201)
        kept = self.client.delete(f"/api/positions/{position.data['id']}/")
        self.assertEqual(kept.status_code, 400)
        self.assertIn("занимают", kept.data["detail"])

        board = next(item for item in self.client.post("/api/boards/", {"title": "Петли"}, format="json").data if item["title"] == "Петли")
        admin_id = self.client.get("/api/me/").data["id"]
        refused = self.client.delete(f"/api/boards/{board['id']}/members/{admin_id}/")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("Администратора", refused.data["detail"])

    def test_file_attaches_to_a_new_board_and_stranger_file_does_not(self):
        self.auth(register(self.client, name="Фурнитура"))
        board_id = next(item["id"] for item in self.client.post("/api/boards/", {"title": "Фурнитура"}, format="json").data if item["title"] == "Фурнитура")
        board = self.client.get(f"/api/boards/{board_id}/").data
        column = board["columns"][0]
        card = self.client.post(
            f"/api/boards/{board_id}/cards/",
            {"column_id": column["id"], "title": "Ручка"},
            format="json",
        )
        card_id = next(item["id"] for column in card.data["columns"] for item in column["cards"])
        BoardField.objects.create(board_id=board_id, key="drawing", label="Чертёж", field_type="file", position=0)
        good = self.client.post(
            f"/api/cards/{card_id}/files/",
            {"field_key": "drawing", "file": SimpleUploadedFile("plan.png", b"png", content_type="image/png")},
            format="multipart",
        )
        self.assertEqual(good.status_code, 200)
        saved = next(item for column in good.data["columns"] for item in column["cards"])
        self.assertEqual(saved["files"][0]["name"], "plan.png")
        bad = self.client.post(
            f"/api/cards/{card_id}/files/",
            {"field_key": "drawing", "file": SimpleUploadedFile("virus.exe", b"exe", content_type="application/octet-stream")},
            format="multipart",
        )
        self.assertEqual(bad.status_code, 400)

        other = register(self.client, name="Чужие")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {other.data['access']}")
        self.assertEqual(self.client.get(f"/api/boards/{board_id}/").status_code, 403)
        self.assertFalse(Board.objects.filter(organization__name="Чужие", title="Фурнитура").exists())
        self.assertEqual(Membership.objects.filter(account="admin").count(), 2)
        self.assertEqual(Card.objects.filter(title="Ручка").count(), 1)
