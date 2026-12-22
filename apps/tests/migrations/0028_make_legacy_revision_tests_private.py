from django.db import migrations


def make_legacy_revision_tests_private(apps, schema_editor):
    Test = apps.get_model("tests", "Test")
    Test.objects.using(schema_editor.connection.alias).filter(
        created_by__isnull=True,
        assigned_group__isnull=True,
        title__startswith="Xatolar ustida mashq: ",
        description__endswith="testida xato qilingan mavzular bo'yicha maxsus tuzilgan mashq.",
        access_type="PUBLIC",
    ).update(access_type="STUDENTS_ONLY", audience_mode="GROUP_ONLY")


class Migration(migrations.Migration):
    dependencies = [("tests", "0027_db_defaults_compat")]

    operations = [
        migrations.RunPython(make_legacy_revision_tests_private, migrations.RunPython.noop),
    ]
