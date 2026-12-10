from django.core.management.base import BaseCommand

from apps.accounts.models import Organization
from apps.boards.models import AuditEvent, Card
from apps.boards.workshop import DEMO_PASSWORD, seed_workshops


class Command(BaseCommand):
    help = "Стирает базу и создаёт Металл, Дерево и Пластик с историей за полгода"

    def handle(self, *args, **options):
        metal, wood, plastic = seed_workshops()
        self.stdout.write(self.style.SUCCESS("Старые записи удалены. Пароль у всех сотрудников — demo."))
        self.stdout.write("Вход: выбрать организацию, затем человека. Логин набирать не нужно.")
        for org_name, accounts in (
            ("Металл", "20 человек, доски «Заказы металла» и «Оснастка и ремонт». Администратор Иван Орлов."),
            ("Дерево", "14 человек, доски «Столярные заказы» и «Кухни и шкафы». Администратор Мария Лесная."),
            ("Пластик", "5 человек, доска «Заказы пластмассы». Администратор Кирилл Формов."),
        ):
            org = Organization.objects.get(name=org_name)
            people = org.memberships.count()
            boards = org.boards.count()
            cards = Card.objects.filter(column__board__organization=org, archived_at__isnull=True).count()
            archived = Card.objects.filter(column__board__organization=org, archived_at__isnull=False).count()
            self.stdout.write(f"{org_name}: {people} сотрудников, {boards} доски, {cards} в работе, {archived} в архиве. {accounts}")
        self.stdout.write(f"Журнал: {AuditEvent.objects.count()} записей с июня по декабрь 2026. Пароль: {DEMO_PASSWORD}.")
        self.stdout.write(f"Первая доска для проверки: «{metal.title}», рядом «{wood.title}» и «{plastic.title}».")
