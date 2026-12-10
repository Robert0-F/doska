from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    ADMIN = "admin", "Администратор"
    WAREHOUSE = "warehouse", "Склад"
    PLANT_DIRECTOR = "plant_director", "Директор завода"
    DIRECTOR = "director", "Директор"
    ACCOUNTANT = "accountant", "Бухгалтер"
    WORKER = "worker", "Работник"


class Position(models.Model):
    organization = models.ForeignKey(
        "Organization", on_delete=models.CASCADE, related_name="positions"
    )
    name = models.CharField("Название", max_length=120)

    class Meta:
        verbose_name = "Должность"
        verbose_name_plural = "Должности"
        unique_together = [("organization", "name")]
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class User(AbstractUser):
    display_name = models.CharField("Отображаемое имя", max_length=120, blank=True)
    position = models.ForeignKey(
        Position,
        verbose_name="Должность",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="people",
    )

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
    is_admin = models.BooleanField("Администратор организации", default=False)
    account = models.CharField("Логин", max_length=150)

    class Meta:
        verbose_name = "Участие в организации"
        verbose_name_plural = "Участия в организации"
        unique_together = [("user", "organization"), ("organization", "account")]

    def __str__(self) -> str:
        return f"{self.user} · {self.organization}"
