from django.db import migrations, models
from django.db.models import F


def copy_amount_to_gift_amount(apps, schema_editor):
    # Donations so far had no shirt, so the whole amount was the gift
    CharitableDonation = apps.get_model("donations", "CharitableDonation")
    CharitableDonation.objects.update(gift_amount=F("amount"))


class Migration(migrations.Migration):
    dependencies = [
        ("donations", "0009_alter_popupviewcount_url"),
    ]

    operations = [
        migrations.AddField(
            model_name="charitabledonation",
            name="gift_amount",
            field=models.PositiveIntegerField(default=0, editable=False),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="charitabledonation",
            name="shirt_value",
            field=models.PositiveIntegerField(
                default=0,
                editable=False,
                help_text="Estimated value in cents of the thank you shirt the donor "
                "accepted; 0 without a shirt.",
            ),
        ),
        migrations.RunPython(copy_amount_to_gift_amount, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="charitabledonation",
            name="gift_amount",
            field=models.PositiveIntegerField(
                editable=False,
                help_text="Full gift in cents, before the shirt's value. Covered "
                "shipping is not included.",
            ),
        ),
        migrations.AlterField(
            model_name="charitabledonation",
            name="amount",
            field=models.PositiveIntegerField(
                editable=False,
                help_text="Tax-deductible amount in cents: the gift less the shirt's "
                "value.",
            ),
        ),
    ]
