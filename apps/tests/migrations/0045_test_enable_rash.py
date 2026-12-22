from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("tests", "0044_attempt_objective_awards"),
    ]

    operations = [
        migrations.AddField(
            model_name="test",
            name="enable_rash",
            field=models.BooleanField(
                db_default=False,
                db_index=True,
                default=False,
                verbose_name="RASH baholash yoqilgan",
            ),
        ),
    ]
