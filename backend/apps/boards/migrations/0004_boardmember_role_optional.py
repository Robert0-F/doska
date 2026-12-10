from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("boards", "0003_cardfile"),
    ]

    operations = [
        migrations.AlterField(
            model_name="boardmember",
            name="role",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
    ]
