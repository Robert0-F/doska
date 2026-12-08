from django.core.management.base import BaseCommand

from apps.boards.seed import DEMO_PASSWORD, seed_demo


class Command(BaseCommand):
    help = "Создаёт демо-завод, роли, доску заказов и правила стадий"

    def handle(self, *args, **options):
        board = seed_demo()
        self.stdout.write(
            self.style.SUCCESS(
                f"Доска «{board.title}» готова. Логин — роль, пароль — {DEMO_PASSWORD}."
            )
        )
