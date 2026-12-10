from django.contrib import admin

from .models import Activity, AuditEvent, Board, BoardMember, Card, Column, Comment, Label


class ColumnInline(admin.TabularInline):
    model = Column
    extra = 0


@admin.register(Board)
class BoardAdmin(admin.ModelAdmin):
    list_display = ("title", "organization")
    inlines = [ColumnInline]


admin.site.register(BoardMember)
admin.site.register(Card)
admin.site.register(Label)
admin.site.register(Comment)
admin.site.register(Activity)


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "message", "actor", "organization")
    list_filter = ("action",)
    search_fields = ("message", "action")
