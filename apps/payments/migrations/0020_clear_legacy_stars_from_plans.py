from django.db import migrations


def clear_legacy_stars(apps, schema_editor):
    SubscriptionPlan = apps.get_model("payments", "SubscriptionPlan")
    SubscriptionPlan.objects.filter(telegram_stars_price__isnull=False).update(
        telegram_stars_price=None
    )


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0019_paymentreceipt_expected_amount_and_more"),
    ]

    operations = [
        migrations.RunPython(clear_legacy_stars, migrations.RunPython.noop),
    ]
