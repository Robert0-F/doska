from django.conf import settings
from django.db import models


class FieldType(models.TextChoices):
    TEXT = "text", "Текст"
    MONEY = "money", "Сумма"
    BOOLEAN = "boolean", "Да/нет"
    FILE = "file", "Файл"


class BoardField(models.Model):
    board = models.ForeignKey("boards.Board", on_delete=models.CASCADE, related_name="fields")
    key = models.SlugField(max_length=40)
    label = models.CharField(max_length=120)
    field_type = models.CharField(max_length=16, choices=FieldType.choices)
    position = models.PositiveIntegerField(default=0)
    editor_roles = models.JSONField(default=list, blank=True)
    editor_user_ids = models.JSONField(default=list, blank=True)
    column_ids = models.JSONField(default=list, blank=True)
    unlock_conditions = models.JSONField(default=list, blank=True)
    show_on_card = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Поле схемы"
        verbose_name_plural = "Поля схемы"
        unique_together = [("board", "key")]
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.label


class Transition(models.Model):
    board = models.ForeignKey("boards.Board", on_delete=models.CASCADE, related_name="transitions")
    from_column = models.ForeignKey(
        "boards.Column", on_delete=models.CASCADE, related_name="transitions_from"
    )
    to_column = models.ForeignKey(
        "boards.Column", on_delete=models.CASCADE, related_name="transitions_to"
    )
    allowed_roles = models.JSONField(default=list)
    require_comment = models.BooleanField(default=False)
    required_fields = models.JSONField(default=list)
    conditions = models.JSONField(default=list, blank=True)
    approval_roles = models.JSONField(default=list, blank=True)
    allowed_user_ids = models.JSONField(default=list, blank=True)
    approval_user_ids = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "Переход"
        verbose_name_plural = "Переходы"
        unique_together = [("from_column", "to_column")]

    def __str__(self) -> str:
        return f"{self.from_column_id} → {self.to_column_id}"


class Approval(models.Model):
    card = models.ForeignKey("boards.Card", on_delete=models.CASCADE, related_name="approvals")
    role = models.CharField(max_length=32)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="card_approvals",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Подпись"
        verbose_name_plural = "Подписи"
        unique_together = [("card", "user")]

    def __str__(self) -> str:
        return f"{self.role} #{self.card_id}"
