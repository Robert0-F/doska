from django.core.management.base import BaseCommand

from apps.boards.seed import DEMO_PASSWORD, seed_demo


class Command(BaseCommand):
    help = "Создаёт демо-организации Металл и Дерево со своими досками и сотрудниками"

    def handle(self, *args, **options):
        board = seed_demo()
        self.stdout.write(
            self.style.SUCCESS(
                f"Доски готовы, в том числе «{board.title}». Пароль сотрудников — {DEMO_PASSWORD}."
            )
        )
