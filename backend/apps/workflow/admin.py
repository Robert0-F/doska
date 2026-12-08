from django.contrib import admin

from .models import BoardField, Transition


@admin.register(BoardField)
class BoardFieldAdmin(admin.ModelAdmin):
    list_display = ("label", "key", "field_type", "board")


@admin.register(Transition)
class TransitionAdmin(admin.ModelAdmin):
    list_display = ("board", "from_column", "to_column", "require_comment")
