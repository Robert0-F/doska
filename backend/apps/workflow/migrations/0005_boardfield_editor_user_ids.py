from django.db import migrations, models


def copy_editors(apps, schema_editor):
    BoardField = apps.get_model("workflow", "BoardField")
    BoardMember = apps.get_model("boards", "BoardMember")
    for field in BoardField.objects.all():
        roles = list(field.editor_roles or [])
        if not roles:
            continue
        ids = list(
            BoardMember.objects.filter(board_id=field.board_id, role__in=roles).values_list("user_id", flat=True)
        )
        field.editor_user_ids = ids
        field.save(update_fields=["editor_user_ids"])


class Migration(migrations.Migration):

    dependencies = [
        ("boards", "0003_cardfile"),
        ("workflow", "0004_boardfield_show_on_card_transition_allowed_user_ids_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="boardfield",
            name="editor_user_ids",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.RunPython(copy_editors, migrations.RunPython.noop),
    ]
