from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    ADMIN = "admin", "Администратор"
    WAREHOUSE = "warehouse", "Склад"
    PLANT_DIRECTOR = "plant_director", "Директор завода"
    DIRECTOR = "director", "Директор"
    ACCOUNTANT = "accountant", "Бухгалтер"
    WORKER = "worker", "Работник"


class User(AbstractUser):
    display_name = models.CharField("Отображаемое имя", max_length=120, blank=True)

    class Meta:
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"

    @property
    def name(self) -> str:
        return self.display_name or self.get_full_name() or self.username

    def __str__(self) -> str:
        return self.name


class Organization(models.Model):
    name = models.CharField("Название", max_length=200, unique=True)

    class Meta:
        verbose_name = "Организация"
        verbose_name_plural = "Организации"

    def __str__(self) -> str:
        return self.name


class Membership(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="memberships"
    )
    role = models.CharField("Роль", max_length=32, choices=Role.choices)

    class Meta:
        verbose_name = "Участие в организации"
        verbose_name_plural = "Участия в организации"
        unique_together = [("user", "organization")]

    def __str__(self) -> str:
        return f"{self.user} · {self.get_role_display()}"
