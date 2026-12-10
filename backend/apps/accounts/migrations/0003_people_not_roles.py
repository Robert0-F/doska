from django.db import migrations, models


def copy_admin_and_account(apps, schema_editor):
    Membership = apps.get_model("accounts", "Membership")
    for item in Membership.objects.select_related("user"):
        item.is_admin = item.role == "admin"
        item.account = item.user.username
        item.save(update_fields=["is_admin", "account"])


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_position"),
    ]

    operations = [
        migrations.AddField(
            model_name="membership",
            name="is_admin",
            field=models.BooleanField(default=False, verbose_name="Администратор организации"),
        ),
        migrations.AddField(
            model_name="membership",
            name="account",
            field=models.CharField(default="", max_length=150, verbose_name="Логин"),
            preserve_default=False,
        ),
        migrations.RunPython(copy_admin_and_account, migrations.RunPython.noop),
        migrations.AlterUniqueTogether(
            name="membership",
            unique_together={("user", "organization"), ("organization", "account")},
        ),
        migrations.RemoveField(
            model_name="membership",
            name="role",
        ),
    ]
