from django.contrib import admin

from .models import Activity, Board, BoardMember, Card, Column, Comment, Label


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
