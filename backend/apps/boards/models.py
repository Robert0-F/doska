import uuid
from pathlib import Path

from django.conf import settings
from django.db import models


class Board(models.Model):
    organization = models.ForeignKey(
        "accounts.Organization", on_delete=models.CASCADE, related_name="boards"
    )
    title = models.CharField("Название", max_length=200)
    background = models.CharField(max_length=20, default="#0b6f9a")
    archive_enabled = models.BooleanField("Архив с последней стадии", default=False)
    archive_user_ids = models.JSONField(default=list, blank=True)
    archive_viewer_ids = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "Доска"
        verbose_name_plural = "Доски"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.title


class BoardMember(models.Model):
    board = models.ForeignKey(Board, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="board_memberships"
    )
    role = models.CharField(max_length=32, blank=True, default="")

    class Meta:
        verbose_name = "Участник доски"
        verbose_name_plural = "Участники доски"
        unique_together = [("board", "user")]

    def __str__(self) -> str:
        return f"{self.user} @ {self.board}"


class Column(models.Model):
    board = models.ForeignKey(Board, on_delete=models.CASCADE, related_name="columns")
    name = models.CharField(max_length=160)
    position = models.PositiveIntegerField(default=0)
    color = models.CharField(max_length=20, default="#6b778c")

    class Meta:
        verbose_name = "Колонка"
        verbose_name_plural = "Колонки"
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.name


class Label(models.Model):
    board = models.ForeignKey(Board, on_delete=models.CASCADE, related_name="labels")
    name = models.CharField(max_length=80)
    color = models.CharField(max_length=20, default="#0c66e4")

    class Meta:
        verbose_name = "Метка"
        verbose_name_plural = "Метки"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.name


class Card(models.Model):
    column = models.ForeignKey(Column, on_delete=models.CASCADE, related_name="cards")
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    code = models.CharField(max_length=20, blank=True)
    position = models.PositiveIntegerField(default=0)
    due_date = models.DateField(null=True, blank=True)
    field_values = models.JSONField(default=dict)
    assignees = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="assigned_cards"
    )
    labels = models.ManyToManyField(Label, blank=True, related_name="cards")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_cards",
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="archived_cards",
    )
    archived_column_name = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Карточка"
        verbose_name_plural = "Карточки"
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.title


def card_file_path(instance, filename: str) -> str:
    suffix = Path(filename).suffix.lower()[:10]
    return f"cards/{instance.card_id}/{uuid.uuid4().hex}{suffix}"


class CardFile(models.Model):
    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="files")
    field_key = models.SlugField(max_length=40)
    stored = models.FileField(upload_to=card_file_path)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=120)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="uploaded_files",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Файл карточки"
        verbose_name_plural = "Файлы карточки"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.original_name


class Checklist(models.Model):
    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="checklists")
    title = models.CharField(max_length=200, default="Состав заказа")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.title


class ChecklistItem(models.Model):
    checklist = models.ForeignKey(Checklist, on_delete=models.CASCADE, related_name="items")
    text = models.CharField(max_length=300)
    done = models.BooleanField(default=False)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.text


class Comment(models.Model):
    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="comments"
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return self.body[:40]


class Activity(models.Model):
    class Kind(models.TextChoices):
        CREATED = "created", "Создание"
        MOVED = "moved", "Перенос"
        COMMENTED = "commented", "Комментарий"
        FIELD_CHANGED = "field_changed", "Поля"
        ASSIGNED = "assigned", "Исполнители"
        UPDATED = "updated", "Правка"
        APPROVED = "approved", "Подпись"
        ARCHIVED = "archived", "Архив"

    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="activities")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="activities"
    )
    kind = models.CharField(max_length=32, choices=Kind.choices)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Событие"
        verbose_name_plural = "Лента"

    def __str__(self) -> str:
        return f"{self.kind} #{self.card_id}"


class AuditEvent(models.Model):
    organization = models.ForeignKey(
        "accounts.Organization",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    action = models.CharField(max_length=64)
    object_type = models.CharField(max_length=64, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    message = models.CharField(max_length=300)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Журнал"
        verbose_name_plural = "Журнал действий"
        indexes = [
            models.Index(fields=["organization", "created_at"]),
            models.Index(fields=["action"]),
        ]

    def __str__(self) -> str:
        return f"{self.action} {self.message}"
